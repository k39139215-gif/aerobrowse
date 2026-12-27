#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "quickjs.h"

typedef const char *(*HostCall)(const char *);
typedef struct { JSRuntime *rt; JSContext *ctx; HostCall call; double deadline; } Host;
static double now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec + ts.tv_nsec / 1e9; }
static int interrupt(JSRuntime *rt, void *opaque) { (void)rt; return now() > ((Host *)opaque)->deadline; }
static JSValue bridge(JSContext *ctx, JSValueConst self, int argc, JSValueConst *argv) {
    (void)self; Host *host = JS_GetContextOpaque(ctx);
    if (!host->call || argc != 1) return JS_ThrowTypeError(ctx, "Host bridge unavailable");
    const char *request = JS_ToCString(ctx, argv[0]);
    if (!request) return JS_EXCEPTION;
    const char *reply = host->call(request); JS_FreeCString(ctx, request);
    if (!reply) return JS_ThrowInternalError(ctx, "Host returned no result");
    return JS_ParseJSON(ctx, reply, strlen(reply), "host-result");
}
void *ab_create(HostCall callback) {
    Host *host = calloc(1, sizeof(*host)); if (!host) return NULL;
    host->rt = JS_NewRuntime(); if (!host->rt) { free(host); return NULL; }
    JS_SetMemoryLimit(host->rt, 64 * 1024 * 1024); JS_SetMaxStackSize(host->rt, 1024 * 1024);
    host->ctx = JS_NewContext(host->rt); if (!host->ctx) { JS_FreeRuntime(host->rt); free(host); return NULL; }
    host->call = callback; host->deadline = now() + 2;
    JS_SetContextOpaque(host->ctx, host); JS_SetInterruptHandler(host->rt, interrupt, host);
    JSValue global = JS_GetGlobalObject(host->ctx);
    JS_SetPropertyStr(host->ctx, global, "__bridge", JS_NewCFunction(host->ctx, bridge, "__bridge", 1));
    JS_FreeValue(host->ctx, global); return host;
}
static char *exception(Host *host) {
    JSValue error = JS_GetException(host->ctx); JSValue stack = JS_GetPropertyStr(host->ctx, error, "stack");
    const char *message = JS_ToCString(host->ctx, error); const char *trace = JS_ToCString(host->ctx, stack);
    size_t length = 8 + (message ? strlen(message) : 0) + (trace ? strlen(trace) : 0);
    char *result = malloc(length);
    if (result) snprintf(result, length, "ERR:%s %s", message ? message : "exception", trace ? trace : "");
    JS_FreeCString(host->ctx, message); JS_FreeCString(host->ctx, trace);
    JS_FreeValue(host->ctx, stack); JS_FreeValue(host->ctx, error); return result;
}
char *ab_eval(void *opaque, const char *source, const char *filename) {
    Host *host = opaque; host->deadline = now() + 2;
    JSValue value = JS_Eval(host->ctx, source, strlen(source), filename, JS_EVAL_TYPE_GLOBAL);
    if (JS_IsException(value)) return exception(host);
    const char *text = JS_ToCString(host->ctx, value); char *result = text ? strdup(text) : NULL;
    JS_FreeCString(host->ctx, text); JS_FreeValue(host->ctx, value); return result;
}
char *ab_jobs(void *opaque) {
    Host *host = opaque; host->deadline = now() + 2; JSContext *context;
    for (int count = 0; count < 2048; count++) {
        int status = JS_ExecutePendingJob(host->rt, &context);
        if (status < 0) return exception(host);
        if (!status) return strdup("0");
    }
    return strdup("ERR:Promise job limit exceeded");
}
void ab_release(void *memory) { free(memory); }
void ab_close(void *opaque) { Host *host = opaque; JS_FreeContext(host->ctx); JS_FreeRuntime(host->rt); free(host); }

#ifdef AERO_PROBE
int main(void) {
    Host *host = ab_create(NULL); if (!host) return 2;
    char *result = ab_eval(host, "6 * 7", "owned-arithmetic");
    if (!result || strcmp(result, "42")) return 3;
    puts(result); fflush(stdout); ab_release(result);
    getchar(); ab_close(host); return 0;
}
#endif
