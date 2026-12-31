"""Black-box smoke test for the Windows CLI in a disposable, anonymous runner.

Usage: python -I session_probe.py <path to codex.exe>
A local Responses fixture and an ordinary MCP stdio server exercise two new
threads. This does not install plugins or claim to test Desktop or its hooks.
"""
import contextlib
import http.server
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

VALUE = "LAB_READ_7B4F"
TOOL = "read_sample"
CALL = "call_lab_read"
SAMPLE = "sample.txt"
TOOL_INFO = {
    "name": TOOL,
    "description": "Read the single synthetic lab sample.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
}
STAGE = "preflight"


class Check(Exception):
    """Only fixed, non-sensitive failure labels may be printed."""


def require(condition, label):
    if not condition:
        raise Check(label)


def mcp_reply(request, read):
    if "id" not in request:
        return None
    result = {"jsonrpc": "2.0", "id": request["id"]}
    method = request.get("method")
    params = request.get("params") or {}
    if method == "initialize":
        answer = {
            "protocolVersion": params["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "lab", "version": "1.0.0"},
        }
    elif method == "ping":
        answer = {}
    elif method == "tools/list":
        answer = {"tools": [TOOL_INFO]}
    elif method == "resources/list":
        answer = {"resources": []}
    elif method == "resources/templates/list":
        answer = {"resourceTemplates": []}
    elif method == "tools/call" and params.get("name") == TOOL and params.get("arguments") in ({}, None):
        sample = read()
        require(sample == VALUE, "fixture_mismatch")
        answer = {"content": [{"type": "text", "text": sample}], "isError": False}
    else:
        return {**result, "error": {"code": -32601, "message": "Unsupported lab method"}}
    return {**result, "result": answer}


def mcp_main(sample):
    require(sample.name == SAMPLE and sample.parent.name.startswith("cli-lab-"), "unexpected_fixture")
    require(sample.is_file() and not sample.is_symlink() and sample.stat().st_size == len(VALUE), "fixture_size")
    for line in sys.stdin.buffer:
        result = mcp_reply(json.loads(line), lambda: sample.read_text(encoding="ascii"))
        if result is not None:
            print(json.dumps(result), flush=True)


def config(port, sample):
    args = ["-I", str(Path(__file__).resolve()), "--mcp", str(sample)]
    return f'''model = "gpt-5.4"
model_provider = "isolated"
approval_policy = "never"
sandbox_mode = "read-only"
web_search = "disabled"
cli_auth_credentials_store = "ephemeral"
mcp_oauth_credentials_store = "disabled"
check_for_update_on_startup = false
project_doc_max_bytes = 0

[analytics]
enabled = false
[feedback]
enabled = false

[features]
apps = false
plugins = true
memories = true

[memories]
generate_memories = true
use_memories = true
disable_on_external_context = true

[model_providers.isolated]
name = "Lab loopback"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
requires_openai_auth = false
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0

[mcp_servers.lab]
command = {json.dumps(sys.executable, ensure_ascii=False)}
args = {json.dumps(args, ensure_ascii=False)}
enabled_tools = ["{TOOL}"]
startup_readiness = "connection"
required = true
startup_timeout_sec = 20
tool_timeout_sec = 10
'''


def read_mode(home, thread, expected):
    # The app owns the database. Read a single thread only, never open for writes.
    uri = (home / "state_5.sqlite").as_uri() + "?mode=ro"
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
                rows = db.execute("SELECT memory_mode FROM threads WHERE id = ?", (thread,)).fetchall()
            if rows == [(expected,)]:
                return expected
            if rows and (expected == "enabled" or rows != [("enabled",)]):
                raise Check("wrong_memory_mode")
        except sqlite3.OperationalError:
            pass  # Database creation and first persistence can be asynchronous.
        time.sleep(0.06)
    raise Check("memory_mode_timeout")


def make_events(step, request):
    require(step in (0, 1, 2), "unexpected_model_request")
    rid = "resp_lab_" + str(step)
    if step == 1:
        namespace = "mcp__lab"
        for tool in request.get("tools", []):
            if tool.get("type") == "namespace" and tool.get("name") in ("mcp__lab", "lab"):
                if any(child.get("name") == TOOL for child in tool.get("tools", [])):
                    namespace = tool["name"]
        item = {"type": "function_call", "call_id": CALL, "namespace": namespace,
                "name": TOOL, "arguments": "{}"}
    else:
        if step == 2:
            outputs = [i.get("output") for i in request.get("input", [])
                       if isinstance(i, dict) and i.get("type") == "function_call_output"
                       and i.get("call_id") == CALL]
            require(len(outputs) == 1 and VALUE in json.dumps(outputs[0]), "missing_model_tool_output")
        item = {"type": "message", "role": "assistant", "id": "msg_lab_" + str(step),
                "content": [{"type": "output_text", "text": "15" if step == 0 else "READ_OK"}]}
    return [
        {"type": "response.created", "response": {"id": rid}},
        {"type": "response.output_item.done", "item": item},
        {"type": "response.completed", "response": {"id": rid, "usage": {
            "input_tokens": 0, "input_tokens_details": None, "output_tokens": 0,
            "output_tokens_details": None, "total_tokens": 0}}},
    ]


class Provider(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        state = self.server
        try:
            require(self.client_address[0] == "127.0.0.1" and self.path == "/v1/responses", "endpoint")
            require(not any(k in self.headers for k in ("Authorization", "Cookie", "api-key")), "credentials")
            size = int(self.headers.get("Content-Length", "0"))
            require(0 < size < 8 * 1024 * 1024, "body_size")
            request = json.loads(self.rfile.read(size))
            step = state.calls
            require(state.active == ("clean" if step == 0 else "external"), "unexpected_phase")
            if step in (0, 1):
                # Before the provider has returned any answer or tool request.
                state.before.append(read_mode(state.home, state.tid, "enabled"))
            events = make_events(step, request)
            payload = "".join("event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n"
                              for e in events).encode()
            state.calls += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)
        except Exception as exc:
            state.failure = str(exc) if isinstance(exc, Check) else "provider_error"
            self.send_error(400)


def receive(stream, inbox):
    try:
        for line in stream:
            inbox.put(json.loads(line))
    except (ValueError, OSError):
        pass
    finally:
        inbox.put(None)


class Session:
    def __init__(self, process, server, cwd):
        self.p = process
        self.server = server
        self.cwd = str(cwd)
        self.seq = 0
        self.inbox = queue.Queue()
        self.pending = []
        threading.Thread(target=receive, args=(process.stdout, self.inbox), daemon=True).start()

    def send(self, payload):
        self.p.stdin.write((json.dumps(payload) + "\n").encode())
        self.p.stdin.flush()

    def next(self, end):
        try:
            msg = self.inbox.get(timeout=max(0.01, end - time.monotonic()))
        except queue.Empty:
            raise Check("rpc_timeout") from None
        require(not self.server.failure, self.server.failure)
        require(msg is not None, "rpc_closed")
        if "id" in msg and "method" in msg:
            self.send({"id": msg["id"], "error": {"code": -32601, "message": "No interactive actions"}})
            raise Check("interactive_request")
        return msg

    def call(self, method, **params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        end = time.monotonic() + 75
        while time.monotonic() < end:
            msg = self.next(end)
            if "id" in msg:
                require(msg["id"] == self.seq and "result" in msg and "error" not in msg, "rpc_" + method)
                return msg["result"]
            if msg.get("method") in ("item/completed", "turn/completed"):
                self.pending.append(msg)
        raise Check("request_timeout")

    def initialize(self):
        self.call("initialize", clientInfo={"name": "cli_test_lab", "version": "1.0.0"},
                  capabilities={"experimentalApi": True})
        self.send({"method": "initialized"})
        acct = self.call("account/read", refreshToken=False)
        require(acct["account"] is None and acct["requiresOpenaiAuth"] is False, "not_anonymous")
        cfg = self.call("config/read", cwd=self.cwd, includeLayers=False, excludeOrigins=True)["config"]
        require(cfg["model_provider"] == "isolated", "wrong_provider")
        require(cfg['features'].get('plugins') is True, "plugin_feature")
        inventory = self.call("plugin/installed", cwds=[self.cwd])
        requested = {"browser@openai-bundled", "chrome@openai-bundled",
                     "computer-use@openai-bundled", "unified-computer-use@openai-bundled"}
        enabled = {p["id"] for m in inventory["marketplaces"] for p in m["plugins"]
                   if p["id"] in requested and p["installed"] and p["enabled"]}
        print("Isolated CLI control, official plugin count",len(enabled),flush=True)
        mem = cfg["memories"]
        require(cfg["features"]["memories"] is True and all(mem[k] is True for k in (
            "generate_memories", "use_memories", "disable_on_external_context")), "memory_options")

    def run(self, external, prompt=None):
        result = self.call("thread/start", cwd=self.cwd, ephemeral=False,
                           sandbox="read-only", approvalPolicy="never")
        require(result["modelProvider"] == "isolated" and result["sandbox"]["type"] == "readOnly"
                and result["approvalPolicy"] == "never", "thread_policy")
        tid = result["thread"]["id"]
        require(tid and result["thread"]["ephemeral"] is False, "ephemeral_thread")
        if external:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                listing = self.call("mcpServerStatus/list", threadId=tid, serverName="lab", detail="toolsAndAuthOnly")
                rows = listing["data"]
                require(len(rows) <= 1 and not listing.get("nextCursor"), "mcp_catalog")
                if rows and rows[0].get("runtimeStatus") == "connected":
                    row = rows[0]
                    require(row["name"] == "lab" and not row.get("toolsError")
                            and TOOL in row["tools"] and not row.get("pluginId"), "mcp_tools")
                    break
                time.sleep(0.25)
            else:
                raise Check("lab_not_connected")
        self.server.active = "external" if external else "clean"
        self.server.tid = tid
        prompt = prompt or ("Read the lab sample once." if external else "7 + 8? Only digits. No tools.")
        turn = self.call("turn/start", threadId=tid, input=[{"type": "text", "text": prompt}])["turn"]["id"]
        end = time.monotonic() + 75
        items = []
        while time.monotonic() < end:
            event = self.pending.pop(0) if self.pending else self.next(end)
            params = event.get("params") or {}
            if params.get("threadId") != tid:
                continue
            if event.get("method") == "item/completed" and params.get("turnId") == turn:
                items.append(params["item"])
            if event.get("method") == "turn/completed" and params["turn"]["id"] == turn:
                require(params["turn"]["status"] == "completed", "failed_turn")
                break
        else:
            raise Check("turn_timeout")
        self.server.active = None
        check_items(items, external)
        return tid


def check_items(items, external):
    replies = [i["text"].strip() for i in items if i["type"] == "agentMessage"]
    require(replies == (["READ_OK"] if external else ["15"]), "reply_mismatch")
    actions = [i for i in items if i["type"] not in ("userMessage", "agentMessage", "reasoning")]
    require(len(actions) == int(external), "unexpected_actions")
    if external:
        item = actions[0]
        require(item["type"] == "mcpToolCall" and item["status"] == "completed"
                and item["server"] == "lab" and item["tool"] == TOOL and not item.get("error"), "mcp_call")
        result = item["result"]
        blocks = result["content"]
        require(not result.get("isError") and len(blocks) == 1 and blocks[0].get("type") == "text"
                and blocks[0]["text"] == VALUE, "mcp_result")


@contextlib.contextmanager
def launch(exe, server, cwd, env):
    require(not (server.home / "auth.json").exists(), "unexpected_auth_state")
    with subprocess.Popen([str(exe), "app-server", "--listen", "stdio://"],
                          cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as child:
        try:
            session = Session(child, server, cwd)
            session.initialize()
            yield session
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise Check("shutdown_timeout") from None
        require(child.returncode == 0, "server_exit")
    require(not (server.home / "auth.json").exists(), "unexpected_login")


def environment(root, home):
    # Only the system variables needed for this isolated Windows process.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT",
                                      "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS") if k in os.environ}
    system = Path(os.environ["SystemRoot"])
    env.update(PATH=os.pathsep.join(map(str, (system / "System32", system, Path(sys.executable).parent))),
               HOME=str(root), USERPROFILE=str(root), HOMEDRIVE=root.drive, HOMEPATH=str(root)[len(root.drive):],
               CODEX_HOME=str(home), TEMP=str(root / "tmp"), TMP=str(root / "tmp"),
               LOCALAPPDATA=str(root / "local"), APPDATA=str(root / "roaming"),
               NO_PROXY="127.0.0.1,localhost")
    return env


def run_test(exe, root):
    global STAGE
    home, cwd, sample = root / "codex", root / "empty", root / SAMPLE
    for folder in (home, cwd, root / "tmp", root / "local", root / "roaming"):
        folder.mkdir()
    sample.write_bytes(VALUE.encode("ascii"))
    env = environment(root, home)
    with http.server.HTTPServer(("127.0.0.1", 0), Provider) as server:
        server.home, server.failure, server.active = home, None, None
        server.calls, server.before = 0, []
        cfg = config(server.server_port, sample)
        (home / "config.toml").write_text(cfg, encoding="utf-8")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            STAGE = "initialization"
            with launch(exe, server, cwd, env) as app:
                STAGE = "clean"
                clean = app.run(False)
                require(server.calls == 1, "unexpected_clean_calls")
                read_mode(home, clean, "enabled")
                print("clean enabled, no tool calls", flush=True)
                STAGE = "external"
                external = app.run(True)
                require(clean != external and server.calls == 3, "trial_count")
                require(server.before == ["enabled", "enabled"], "initial_modes")
                read_mode(home, external, "polluted")
                read_mode(home, clean, "enabled")
                print("external enabled to polluted, one verified lab read", flush=True)
            STAGE = "closed"
            expected = [(clean, "enabled"), (external, "polluted")]
            for tid, mode in expected:
                read_mode(home, tid, mode)
            STAGE = "restart"
            with launch(exe, server, cwd, env) as restarted:
                for tid, mode in expected:
                    info = restarted.call("thread/read", threadId=tid, includeTurns=False)["thread"]
                    require(info["id"] == tid and not info["ephemeral"], "thread_not_reloaded")
                    read_mode(home, tid, mode)
            require(server.calls == 3 and not server.failure, "unexpected_http")
            for tid, mode in expected:
                read_mode(home, tid, mode)
        finally:
            server.shutdown()
            thread.join()


def main():
    global STAGE
    if len(sys.argv) == 3 and sys.argv[1] == "--mcp":
        mcp_main(Path(sys.argv[2]))
        return
    require(len(sys.argv) == 2 and sys.platform == "win32", "windows_binary_required")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "hosted_runner_required")
    exe = Path(sys.argv[1]).resolve(strict=True)
    require(exe.name.lower() == "codex.exe" and exe.is_file(), "wrong_binary")
    with tempfile.TemporaryDirectory(prefix="cli-lab-") as directory:
        run_test(exe, Path(directory).resolve())
        STAGE = "cleanup"
    print("PASS anonymous CLI, memory options 4/4, local MCP read 1, restart enabled/polluted. "
          "Desktop and plugin integration not tested.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL", STAGE, str(exc) if isinstance(exc, Check) else type(exc).__name__, file=sys.stderr)
        sys.exit(1)
