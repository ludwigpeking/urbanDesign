"""Bridge that lets Claude Code operate inside this running Blender session.

Run this once from Blender's Scripting workspace (Open > Run Script). It
registers a background timer that once per second:

  - writes a heartbeat file so Claude knows the bridge is alive, and
  - executes any command_*.py file Claude drops into the bridge folder,
    writing stdout / errors to a matching *.result.json.

It executes only files from the bridge folder below, inside this Blender
session, and never blocks the UI. To stop it, just close Blender.
"""

import contextlib
import io
import json
import pathlib
import time
import traceback

import bpy

BRIDGE_DIRECTORY = pathlib.Path(
    r"C:\Users\qli\Desktop\IT\2607_BetterBeijing\blender_bridge"
)
POLL_INTERVAL_SECONDS = 1.0
DRIVER_NAMESPACE_KEY = "claude_bridge_poll_function"


def take_viewport_screenshot(output_path):
    """Save a screenshot of the whole Blender window to output_path."""
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window, screen=window.screen):
        bpy.ops.screen.screenshot(filepath=str(output_path))
    return str(output_path)


def execute_pending_commands():
    try:
        (BRIDGE_DIRECTORY / "heartbeat.txt").write_text(str(time.time()))
        for command_path in sorted(BRIDGE_DIRECTORY.glob("command_*.py")):
            # Skip files still being written.
            if time.time() - command_path.stat().st_mtime < 0.5:
                continue
            output_buffer = io.StringIO()
            status = "ok"
            try:
                command_source = command_path.read_text(encoding="utf-8")
                command_namespace = {
                    "bpy": bpy,
                    "take_viewport_screenshot": take_viewport_screenshot,
                    "__name__": "__main__",
                }
                with contextlib.redirect_stdout(output_buffer):
                    exec(
                        compile(command_source, str(command_path), "exec"),
                        command_namespace,
                    )
            except Exception:
                status = "error"
                output_buffer.write(traceback.format_exc())
            result_path = command_path.with_name(command_path.stem + ".result.json")
            result_path.write_text(
                json.dumps({"status": status, "output": output_buffer.getvalue()}),
                encoding="utf-8",
            )
            command_path.rename(command_path.with_name(command_path.name + ".done"))
    except Exception:
        pass  # the timer must never die on an unexpected error
    return POLL_INTERVAL_SECONDS


def start_bridge():
    BRIDGE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    previous_poll_function = bpy.app.driver_namespace.get(DRIVER_NAMESPACE_KEY)
    if previous_poll_function is not None and bpy.app.timers.is_registered(
        previous_poll_function
    ):
        print("Claude bridge is already running.")
        return
    bpy.app.driver_namespace[DRIVER_NAMESPACE_KEY] = execute_pending_commands
    bpy.app.timers.register(execute_pending_commands, first_interval=1.0)
    print(f"Claude bridge running, watching {BRIDGE_DIRECTORY}")


start_bridge()
