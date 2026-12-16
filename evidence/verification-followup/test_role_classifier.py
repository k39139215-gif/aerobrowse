from process_roles import role


def test_playwright_driver_is_identified_from_executable_and_arguments():
    command = [
        "/venv/site-packages/playwright/driver/node",
        "/venv/site-packages/playwright/driver/package/cli.js",
        "run-driver",
    ]
    assert role(command, "node-MainThread", 1, "direct") == "Playwright Node driver"


def test_unrelated_node_process_remains_unknown():
    assert role(["/usr/bin/node", "server.js"], "node", 1, "direct") == "Unknown"


def test_empty_command_remains_unknown():
    assert role([], "unknown", 1, "direct") == "Unknown"


def test_shell_launcher_named_chromium_is_not_the_browser_binary():
    command = [
        "/bin/sh",
        "/tmp/aero-worker-example/aero-launch-example/chromium",
        "--headless",
    ]
    assert role(command, "chromium", 1, "sdk") == "AeroBrowse launch script"
