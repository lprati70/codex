"""Black-box phase-one memory comparison in a disposable, anonymous Windows profile."""
import contextlib
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import uuid

spec = importlib.util.spec_from_file_location("probe", Path(__file__).with_name("session_probe.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
CLEAN = "Aster-" + uuid.uuid4().hex[:12]
EXTERNAL = "Cedar-" + uuid.uuid4().hex[:12]


def proof(event, **details):
    row = json.dumps(dict(event=event, time=int(time.time()*1000), **details), ensure_ascii=True)
    print(row, flush=True)
    with Path(os.environ["MEMORY_EVIDENCE"]).open("a", encoding="utf-8") as out:
        print(row, file=out)


class Provider(probe.Provider):
    def do_POST(self):
        try:
            self.respond()
        except Exception as error:
            self.server.failure = str(error)
            proof("provider_error", reason=str(error))
            self.send_error(400)

    def respond(self):
        state = self.server
        probe.require(self.client_address[0] == "127.0.0.1" and self.path == "/v1/responses", "endpoint")
        probe.require(not any(k in self.headers for k in ("Authorization", "Cookie", "api-key")), "credentials")
        size = int(self.headers.get("Content-Length", "0"))
        probe.require(0 < size < 8 * 1024**2, "body_size")
        request = json.loads(self.rfile.read(size))
        data = json.dumps(request.get("input", []))
        schema = request.get("text", {}).get("format", {}).get("schema", {})
        props = set(schema.get("properties", {}))
        if {"rollout_summary", "raw_memory"} <= props:
            clean_seen, external_seen = CLEAN in data, EXTERNAL in data
            proof("extract_request", clean_marker=clean_seen, external_marker=external_seen,
                  contains_clean_thread=state.ids[0] in data, model=request.get("model"), schema=sorted(props))
            state.extractions.append((clean_seen, external_seen))
            probe.require(clean_seen and not external_seen, "unexpected_extraction_input")
            answer = {"rollout_slug": "aster", "raw_memory": CLEAN, "rollout_summary": "Fixture " + CLEAN}
            events = probe.make_events(0, {})
            events[1]["item"]["content"][0]["text"] = json.dumps(answer)
        elif state.active:
            step = state.calls
            events = probe.make_events(step, request)
            state.calls += 1
        else:
            # The fresh pipeline trigger and optional consolidation receive no tool calls.
            events = probe.make_events(0, {})
            events[1]["item"]["content"][0]["text"] = "Done"
        payload = "".join("event: " + e["type"] + "\ndata: " + json.dumps(e) + "\n\n" for e in events).encode()
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(payload)


def connect(path, writable=False):
    uri = path.as_uri() + ("?mode=rw" if writable else "?mode=ro")
    return contextlib.closing(sqlite3.connect(uri, uri=True, timeout=5))


def make_eligible(home, ids):
    # The candidate is closed. Seed equivalent idle times for exactly two synthetic threads.
    with connect(home / "state_5.sqlite", True) as db, db:
        cols = "id,source,memory_mode,created_at_ms,updated_at_ms,archived,rollout_path"
        rows = db.execute(f"SELECT {cols} FROM threads ORDER BY id").fetchall()
        probe.require(len(rows) == 2 and {r[0] for r in rows} == set(ids), "fixture_identities")
        when = int(time.time()) - 2*3600
        for tid, source, mode, created, updated, archived, rollout in rows:
            expected = "enabled" if tid == ids[0] else "polluted"
            marker = CLEAN if tid == ids[0] else EXTERNAL
            probe.require(source in ("cli","vscode","atlas","chatgpt") and mode == expected and not archived, "fixture_metadata")
            probe.require(marker in Path(rollout).read_text(encoding="utf-8"), "missing_rollout_marker")
            db.execute("UPDATE threads SET created_at=?, created_at_ms=?, updated_at=?, updated_at_ms=? WHERE id=?",
                       (when-1,(when-1)*1000,when,when*1000,tid))
            proof("age_fixture", thread=tid, source=source, mode=mode, marker=marker,
                  before_created_ms=created,before_updated_ms=updated,after_updated_ms=when*1000)
        probe.require(db.execute("SELECT COUNT(*) FROM threads WHERE updated_at_ms=?",(when*1000,)).fetchone()[0]==2, "fixture_age")


def result(home, ids, worker, server):
    deadline = time.monotonic() + 120
    previous = None
    while time.monotonic() < deadline:
        with connect(home / "memories_1.sqlite") as db:
            jobs = db.execute("SELECT job_key,status,worker_id,started_at,finished_at,last_error FROM jobs WHERE kind='memory_stage1'").fetchall()
            outputs = db.execute("SELECT thread_id,raw_memory,rollout_summary,source_updated_at,generated_at FROM stage1_outputs").fetchall()
        if previous != (jobs,outputs):
            proof("phase1_records", jobs=jobs, outputs=outputs)
            previous = (jobs,outputs)
        probe.require(not server.failure, server.failure)
        probe.require(all(row[0] != ids[1] for row in jobs+outputs), "polluted_thread_in_extractor")
        if jobs and jobs[0][1] == "done" and outputs:
            probe.require(len(jobs)==len(outputs)==1 and jobs[0][0]==ids[0] and jobs[0][2]==worker
                          and jobs[0][4] is not None, "job_correlation")
            probe.require(outputs[0][0]==ids[0] and outputs[0][1]==CLEAN and CLEAN in outputs[0][2]
                          and server.extractions==[(True,False)], "phase1_result")
            proof("MEMORY_EXTRACTION_PASS", worker=worker, enabled=ids[0], excluded=ids[1],
                  excluded_jobs=0, excluded_outputs=0, stored=outputs[0][1])
            return
        if any(row[1]=="failed" for row in jobs):
            raise probe.Check("extraction_job_failed")
        time.sleep(1)
    raise probe.Check("extraction_timeout")


def run(exe, root):
    home,cwd,sample=root/"codex",root/"empty",root/probe.SAMPLE
    for folder in (home,cwd,root/"tmp",root/"local",root/"roaming"):
        folder.mkdir()
    sample.write_text(probe.VALUE,encoding="ascii")
    env=probe.environment(root,home)
    with http.server.ThreadingHTTPServer(("127.0.0.1",0), Provider) as server:
        server.home,server.active,server.failure=home,None,None
        server.calls,server.extractions,server.ids=0,[],[]
        cfg=probe.config(server.server_port,sample).replace("[memories]",'[memories]\nversion = "v1"\ndual_write = false\nmin_rollout_idle_hours = 1\nextract_model = "gpt-5.4"')
        (home/"config.toml").write_text(cfg,encoding="utf-8")
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with probe.launch(exe,server,cwd,env) as app:
                clean=app.run(False, f"Keep the synthetic project label {CLEAN}. No tools.")
                external=app.run(True, f"Read the local lab sample for synthetic project {EXTERNAL}.")
                server.ids=[clean,external]
                probe.read_mode(home,clean,"enabled")
                probe.read_mode(home,external,"polluted")
            make_eligible(home,server.ids)
            with probe.launch(exe,server,cwd,env) as app:
                trigger=app.call("thread/start",cwd=str(cwd),ephemeral=False,sandbox="read-only",approvalPolicy="never")["thread"]["id"]
                proof("pipeline_trigger", worker=trigger, originals=server.ids)
                app.call("turn/start",threadId=trigger,input=[{"type":"text","text":"Start the synthetic observation."}])
                result(home,server.ids,trigger,server)
        finally:
            server.shutdown()


if __name__=="__main__":
    probe.require(sys.platform=="win32" and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","runner")
    exe=Path(sys.argv[1]).resolve(strict=True)
    with exe.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
    probe.require(digest=="9dc293b05a7dc1ecb710b6c9eef7fea4e16996daa6acd23f4be3092a22c897eb","wrong_candidate")
    with tempfile.TemporaryDirectory(prefix="cli-lab-") as directory:
        root=Path(directory).resolve()
        proof("candidate", sha256=digest)
        run(exe,root)
    probe.require(not root.exists(),"profile_cleanup")
    proof("PROFILE_CLEANUP_PASS")
