"""Owned sessions with serialized, killable process workers and bounded admission."""

import asyncio
import json
import logging
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from aerobrowse.errors import AeroError
from aerobrowse.observability import Metrics, request_log
from aerobrowse.runtime import ProcessWorker, ResourceLimits, ResourcePool
from aerobrowse.tokens import finish_response

log = logging.getLogger("aerobrowse.requests")


@dataclass
class Session:
    owner: str
    worker: ProcessWorker
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = field(default_factory=time.monotonic)
    created: float = field(default_factory=time.monotonic)
    closed: bool = False
    pending: int = 0


class SessionManager:
    def __init__(
        self,
        max_sessions: int = 8,
        idle_timeout: float = 300,
        request_timeout: float = 45,
        *,
        resource_limits: ResourceLimits | None = None,
        allow_networks: tuple[str, ...] = (),
    ):
        if (
            not 1 <= max_sessions <= 64
            or not 0 < idle_timeout <= 3600
            or not 0 < request_timeout <= 120
        ):
            raise ValueError("Invalid session limits")
        self.max_sessions = max_sessions
        self.idle_timeout = idle_timeout
        self.request_timeout = request_timeout
        self.pool = ResourcePool(resource_limits, allow_networks=allow_networks)
        self._sessions: dict[str, Session] = {}
        self._retiring: dict[str, Session] = {}
        self._cleanup_tasks: set[asyncio.Task[None]] = set()
        self._shutdown_task: asyncio.Task[None] | None = None
        self._reaper: asyncio.Task | None = None
        self.closed = False
        self._telemetry = Metrics()
        self._prepared_worker: ProcessWorker | None = None
        self._prepare_lock = asyncio.Lock()
        self._prepare_enabled = False
        self.metrics = {"requests": 0, "failures": 0, "cancelled": 0, "timeouts": 0}

    async def prepare(self) -> None:
        """Prepare a never-used worker while the server has no active sessions."""
        self._prepare_enabled = True
        async with self._prepare_lock:
            if self.closed or self.active_sessions or self._prepared_worker is not None:
                return
            worker = ProcessWorker(self.pool)
            try:
                async with asyncio.timeout(self.request_timeout):
                    result = await asyncio.to_thread(worker.call, "prepare", (), {})
                if (
                    result.get("success")
                    and not self.closed
                    and not self.active_sessions
                ):
                    self._prepared_worker = worker
                    return
            except (AeroError, OSError, TimeoutError):
                log.warning("worker_preparation_failed")
            finally:
                if self._prepared_worker is not worker:
                    await asyncio.to_thread(worker.terminate)

    @property
    def active_sessions(self) -> int:
        return len(self._sessions) + len(self._retiring)

    async def create(self, owner: str) -> str:
        if self.closed:
            raise AeroError("RUNTIME_CLOSED", "Session manager has shut down")
        if not owner:
            raise AeroError(
                "SESSION_OWNER_REQUIRED", "Transport session identity is required"
            )
        async with self._prepare_lock:
            pass
        await self.expire()
        if self.closed:
            raise AeroError("RUNTIME_CLOSED", "Session manager has shut down")
        if self.active_sessions >= self.max_sessions:
            raise AeroError("SESSION_LIMIT", "Maximum browser sessions reached")
        limits = self.pool.limits
        if (self.active_sessions + 1) * limits.processes > limits.global_processes or (
            self.active_sessions + 1
        ) * limits.memory_bytes > limits.global_memory_bytes:
            raise AeroError(
                "SESSION_RESOURCE_LIMIT",
                "Aggregate pool cannot reserve another session budget",
            )
        sid = secrets.token_urlsafe(32)
        worker, self._prepared_worker = self._prepared_worker, None
        self._sessions[sid] = Session(owner, worker or ProcessWorker(self.pool))
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.create_task(self._reap())
        return sid

    def _owned(self, owner: str, sid: str) -> Session:
        session = self._sessions.get(sid)
        if (
            not session
            or session.closed
            or not secrets.compare_digest(session.owner, owner)
        ):
            raise AeroError(
                "SESSION_NOT_FOUND",
                "Session does not exist or is not owned by this client",
            )
        return session

    async def call(
        self, owner: str, sid: str, operation: str, *args: Any, **kwargs: Any
    ) -> dict[str, Any]:
        request_id, start = uuid.uuid4().hex, time.monotonic()
        admitted: Session | None = None
        try:
            session = self._owned(owner, sid)
            if self._expired(session):
                await self.close(owner, sid)
                raise AeroError("SESSION_EXPIRED", "Session expired")
            if session.pending >= 16:
                raise AeroError("SESSION_BUSY", "Session request queue is full")
            session.pending += 1
            admitted = session
            async with asyncio.timeout(self.request_timeout), session.lock:
                self._owned(owner, sid)
                session.last_used = time.monotonic()
                remaining_lifetime = self.pool.limits.lifetime_seconds - (
                    time.monotonic() - session.created
                )
                async with asyncio.timeout(remaining_lifetime):
                    result = await asyncio.to_thread(
                        session.worker.call,
                        operation,
                        args,
                        kwargs,
                        envelope=(request_id, sid),
                    )
                session.last_used = time.monotonic()
        except AeroError as exc:
            result = exc.result()
            if exc.code.startswith("WORKER_"):
                await self.close(owner, sid)
        except TimeoutError:
            self.metrics["timeouts"] += 1
            await self.close(owner, sid)
            result = AeroError(
                "TIMEOUT", "Request timed out; worker was terminated"
            ).result()
        except asyncio.CancelledError:
            self.metrics["cancelled"] += 1
            cancelled = AeroError("CANCELLED", "Request cancelled").result()
            self._telemetry.observe(
                operation, cancelled, (time.monotonic() - start) * 1000
            )
            request_log(
                request_id, sid, operation, cancelled, (time.monotonic() - start) * 1000
            )
            await self.close(owner, sid)
            raise
        except (OSError, ValueError, TypeError, RuntimeError):
            log.error(
                json.dumps(
                    {
                        "request_id": request_id,
                        "operation": operation,
                        "error_code": "INTERNAL_ERROR",
                    }
                )
            )
            await self.close(owner, sid)
            result = AeroError("INTERNAL_ERROR", "Browser request failed").result()
        finally:
            if admitted is not None:
                admitted.pending -= 1
        result = finish_response(result, request_id, sid)
        self.metrics["requests"] += 1
        if not result.get("success"):
            self.metrics["failures"] += 1
        duration_ms = (time.monotonic() - start) * 1000
        self._telemetry.observe(operation, result, duration_ms)
        self._sample_memory()
        request_log(request_id, sid, operation, result, duration_ms)
        return result

    def _sample_memory(self) -> None:
        self._telemetry.sample_memory(
            session.worker.pid
            for session in (*self._sessions.values(), *self._retiring.values())
        )

    def metrics_snapshot(self) -> dict[str, Any]:
        """Operator-only aggregate; intentionally not exposed as an MCP tool."""
        self._sample_memory()
        return self._telemetry.snapshot(self.active_sessions)

    def metrics_prometheus(self) -> str:
        self._sample_memory()
        return self._telemetry.prometheus(self.active_sessions)

    def _expired(self, session: Session) -> bool:
        now = time.monotonic()
        return (
            now - session.last_used > self.idle_timeout
            or now - session.created > self.pool.limits.lifetime_seconds
        )

    async def close(self, owner: str, sid: str) -> dict[str, Any]:
        try:
            session = self._owned(owner, sid)
        except AeroError as exc:
            return exc.result()
        session.closed = True
        self._sessions.pop(sid)
        self._retiring[sid] = session
        cleanup = asyncio.create_task(asyncio.to_thread(session.worker.terminate))
        self._cleanup_tasks.add(cleanup)

        def completed(task: asyncio.Task[None]) -> None:
            self._cleanup_tasks.discard(task)
            if not task.cancelled() and task.exception() is None:
                self._retiring.pop(sid, None)

        cleanup.add_done_callback(completed)
        try:
            # Shield kernel termination from caller cancellation; retain slot until completion.
            await asyncio.shield(cleanup)
        except (AeroError, OSError):
            log.error(
                json.dumps(
                    {
                        "session_id": sid,
                        "operation": "close",
                        "error_code": "CLEANUP_FAILED",
                    }
                )
            )
            return AeroError(
                "CLEANUP_FAILED", "Worker termination could not be verified"
            ).result()
        self._retiring.pop(sid, None)
        if self._prepare_enabled:
            await self.prepare()
        return {"success": True, "session_id": sid}

    async def expire(self) -> None:
        prepared = self._prepared_worker
        if (
            prepared is not None
            and time.monotonic() - prepared.started > self.idle_timeout
        ):
            self._prepared_worker = None
            await asyncio.to_thread(prepared.terminate)
        for sid, session in tuple(self._sessions.items()):
            if not session.lock.locked() and self._expired(session):
                await self.close(session.owner, sid)

    async def _reap(self) -> None:
        while self._sessions:
            await asyncio.sleep(
                min(1, self.idle_timeout, self.pool.limits.lifetime_seconds)
            )
            await self.expire()

    async def close_all(self) -> None:
        self.closed = True
        if self._shutdown_task is None:
            self._shutdown_task = asyncio.create_task(self._shutdown())

            def completed(task: asyncio.Task[None]) -> None:
                # Observe failures even when every caller cancelled its wait.
                if not task.cancelled() and task.exception() is not None:
                    log.error("session_manager_shutdown_failed")

            self._shutdown_task.add_done_callback(completed)
        await asyncio.shield(self._shutdown_task)

    async def _shutdown(self) -> None:
        async with self._prepare_lock:
            prepared, self._prepared_worker = self._prepared_worker, None
        if prepared is not None:
            await asyncio.to_thread(prepared.terminate)
        if self._reaper and self._reaper is not asyncio.current_task():
            self._reaper.cancel()
            await asyncio.gather(self._reaper, return_exceptions=True)
        await asyncio.gather(
            *(
                self.close(session.owner, sid)
                for sid, session in tuple(self._sessions.items())
            )
        )
        # A concurrent close may already have moved a worker out of _sessions.
        # Await its shielded kernel cleanup before releasing the aggregate pool.
        if self._cleanup_tasks:
            await asyncio.gather(
                *(asyncio.shield(task) for task in tuple(self._cleanup_tasks))
            )
        if self._retiring:
            raise AeroError(
                "CLEANUP_FAILED", "Worker termination could not be verified"
            )
        self.pool.close()
