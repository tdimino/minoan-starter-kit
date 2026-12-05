"""Comprehensive offline unit and stub-server tests for subq-orchestrator ($0 spend)."""
from __future__ import annotations

import http.server
import json
import os
import stat
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import citations as ct  # noqa: E402
import context_pack as cp  # noqa: E402
import savant_client as sc  # noqa: E402
import savant_exec as se  # noqa: E402
import soul_engine as soul_mod  # noqa: E402


def _tiny_png_bytes(meta_text: bytes = b"") -> bytes:
    w, h = 4, 4
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    txt = chunk(b"tEXt", b"Comment\x00" + meta_text) if meta_text else b""
    idat = chunk(b"IDAT", zlib.compress(raw))
    iend = chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + ihdr + txt + idat + iend


def _tiny_compressed_pdf_bytes(text_inside: bytes = b"HELLO PDF", page_count: int = 3) -> bytes:
    stream_body = zlib.compress(b"BT /F1 12 Tf (" + text_inside + b") Tj ET")
    return (
        b"%PDF-1.5\n"
        + f"1 0 obj<</Type/Pages/Count {page_count}>>endobj\n".encode("ascii")
        + f"2 0 obj<</Length {len(stream_body)}/Filter/FlateDecode>>\nstream\n".encode("ascii")
        + stream_body
        + b"\nendstream\nendobj\n%%EOF\n"
    )


class _StubState:
    def __init__(self):
        self.requests: list[tuple[str, dict]] = []
        self.chat_mode = "ok"
        self.fail_first_n = 0
        self.served_model = "subq-savant-1.4"
        self.snap_served_model = "subq-snap-latest"
        self.reply_text = '## Answer\nVerified claim [src/app.py:L2] "return x + 1".\n\nNo reasoning for this answer was recorded.'
        self.finish_reason = "stop"
        self.cached_tokens = 120
        self.snap_overrides: dict[str, dict] = {}


class _Handler(http.server.BaseHTTPRequestHandler):
    state: _StubState

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        if self.path == "/v1/models":
            if self.state.chat_mode == "models_500":
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"models down"}}')
                return
            payload = {
                "object": "list",
                "data": [
                    {"id": "subq-savant-1.4", "object": "model"},
                    {"id": "subq-savant-latest", "object": "model"},
                    {"id": "subq-snap-latest", "object": "model"},
                ],
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        self.state.requests.append((self.path, body))

        if self.state.fail_first_n > 0:
            self.state.fail_first_n -= 1
            fake_proj = "sk-proj-" + ("b" * 32)
            raw = json.dumps({"error": {"message": f"rate limit {fake_proj}"}}).encode("utf-8")
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Retry-After", "0.01")
            self.end_headers()
            self.wfile.write(raw)
            return

        if self.path == "/v1/chat/completions":
            if self.state.chat_mode == "http401_echo_key":
                auth = self.headers.get("Authorization", "")
                raw = json.dumps({"error": {"message": f"bad key: {auth}"}}).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return

            if self.state.chat_mode == "json200_error":
                raw = json.dumps({"error": {"message": "gateway overloaded"}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(raw)
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("x-request-id", "req_stub_123")
            self.end_headers()

            if self.state.chat_mode == "drop_before_done":
                c = {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [{"index": 0, "delta": {"content": "partial text"}, "finish_reason": "stop"}],
                }
                self.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
                return

            chunks = [
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
                },
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [{"index": 0, "delta": {"reasoning": None}, "finish_reason": None}],
                },
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [{"index": 0, "delta": {"reasoning": None}, "finish_reason": None}],
                },
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": self.state.reply_text, "reasoning": "rt1.0.stubsig=="},
                            "finish_reason": None,
                        }
                    ],
                },
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [{"index": 0, "delta": {"reasoning": None}, "finish_reason": self.state.finish_reason}],
                },
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 200,
                        "completion_tokens": 45,
                        "total_tokens": 245,
                        "prompt_tokens_details": {"cached_tokens": self.state.cached_tokens},
                        "completion_tokens_details": {"reasoning_tokens": 30},
                    },
                },
            ]
            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return

        if self.path == "/v1/systemone":
            if self.state.chat_mode == "snap500":
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"snap failure"}}')
                return

            answers = {}
            for k, q in body["questions"].items():
                if k in self.state.snap_overrides:
                    answers[k] = self.state.snap_overrides[k]
                    continue
                qt = q["type"]
                if qt == "noul":
                    answers[k] = {"type": "noul", "noul": 0.12}
                elif qt == "choice":
                    first_opt = next(iter(q["criteria"]))
                    answers[k] = {
                        "type": "choice",
                        "choice": first_opt,
                        "probabilities": {opt: (0.85 if opt == first_opt else 0.15) for opt in q["criteria"]},
                        "confidence": 0.82,
                    }
                elif qt == "score":
                    answers[k] = {
                        "type": "score",
                        "score": 1.25,
                        "legend": {str(i): label for i, label in enumerate(q["criteria"])},
                        "probabilities": {str(i): 1.0 / len(q["criteria"]) for i in range(len(q["criteria"]))},
                        "confidence": 0.79,
                    }
            resp = {"model": self.state.snap_served_model, "answers": answers, "usage": {"input_tokens": 150, "output_tokens": 0}}
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("x-request-id", "req_snap_456")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self.send_error(404)


class SubqOrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "repo"
        (self.work / "src").mkdir(parents=True)
        (self.work / "CLAUDE.md").write_text("# Repo Rules\nAlways test edge cases.\n", encoding="utf-8")
        (self.work / "src/app.py").write_text("def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8")

        self.state = _StubState()
        handler_cls = type("BoundHandler", (_Handler,), {"state": self.state})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        self.old_cwd = Path.cwd()
        os.chdir(self.work)

        self.env_backup = dict(os.environ)
        os.environ["SUBQ_BASE_URL"] = f"http://127.0.0.1:{self.port}/v1"
        os.environ["BASETEN_BASE_URL"] = f"http://127.0.0.1:{self.port}/v1"
        os.environ["SUBQ_API_KEY"] = "subq_test_dummy_token_for_local_stub_12345"
        os.environ["SUBQ_ORCH_DATA_DIR"] = str(self.root / "data")
        os.environ["SUBQ_ORCH_ENV_FILES"] = ""
        os.environ["SUBQ_ORCH_BACKOFF"] = "0.01"
        os.environ["SUBQ_ORCH_CONFIG"] = str(self.root / "custom-config.json")
        (self.root / "custom-config.json").write_text(
            json.dumps({"gate_usd": 0.50, "daily_ceiling_usd": 10.0, "egress_denylist": ["secretperson@private.org"]}),
            encoding="utf-8",
        )

    def tearDown(self):
        os.chdir(self.old_cwd)
        os.environ.clear()
        os.environ.update(self.env_backup)
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    # --- Context Packing, Security & Egress Guards ---

    def test_prefix_cache_deterministic_ordering_and_unmatched_glob(self):
        (self.work / "src/zebra.py").write_text("z = 1\n", encoding="utf-8")
        files, _ = cp.collect([str(self.work)])
        self.assertEqual([f.path for f in files], ["CLAUDE.md", "src/app.py", "src/zebra.py"])
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--context", "src/*.nonexistent"]), se.EXIT_USAGE)

    def test_symlink_escape_and_symlink_dotenv_blocked(self):
        outside = self.root / "outside_secret.txt"
        outside.write_text("plain note outside repo\n", encoding="utf-8")
        (self.work / "src/escaped.txt").symlink_to(outside)

        local_cfg = self.work / "src/plain.cfg"
        local_cfg.write_text("PORT=8080\n", encoding="utf-8")
        (self.work / ".env").symlink_to(local_cfg)

        files, skipped = cp.collect([str(self.work)])
        packed_paths = {f.path for f in files}
        self.assertNotIn("src/escaped.txt", packed_paths)
        self.assertTrue(any("symlink outside context root" in why for _, why in skipped))
        self.assertTrue(any(why == "credentials file" for p, why in skipped if ".env" in p))
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--context", ".env"]), se.EXIT_EGRESS)

    def test_nan_inf_and_negative_numeric_flags_rejected(self):
        (self.work / ".claude/rules").mkdir(parents=True)
        (self.work / ".claude/rules/paid-api-spend.md").write_text("Zero gate.\n", encoding="utf-8")
        for bad in ("nan", "inf", "-1"):
            self.assertEqual(
                se.main(["run", "reader", "Brief.", "--context", ".", "--approved-usd", bad, "--quiet"]),
                se.EXIT_USAGE,
            )
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--answer-tokens", "0"]), se.EXIT_USAGE)
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--reasoning-tokens", "-5"]), se.EXIT_USAGE)
        self.assertEqual(len(self.state.requests), 0)

    def test_cross_directory_spend_rule_enforced_when_cwd_outside_repo(self):
        (self.work / ".claude/rules").mkdir(parents=True)
        (self.work / ".claude/rules/paid-api-spend.md").write_text("Zero gate.\n", encoding="utf-8")
        os.chdir(self.root)  # CWD has NO spend rule; target --context repo DOES!
        self.assertEqual(
            se.main(["run", "reader", "Brief.", "--context", str(self.work / "src"), "--quiet"]),
            se.EXIT_GATE,
        )
        self.assertEqual(len(self.state.requests), 0)

    def test_daily_ceiling_blocks_overspend(self):
        se.append_ledger({"time": se.dt.datetime.now().isoformat(timespec="seconds"), "cost": 9.995, "kind": "savant"})
        rc = se.main(["run", "reader", "Brief.", "--context", ".", "--approved-usd", "1.0", "--quiet"])
        self.assertEqual(rc, se.EXIT_GATE)
        self.assertEqual(len(self.state.requests), 0)

    def test_egress_allow_normalizes_paths_and_blocks_synthetic_labels_and_schema_unicode_escape(self):
        fake_ant = "sk-ant-api03-" + ("a" * 32)
        leak = self.work / "src/leak.py"
        leak.write_text(f'TOKEN = "{fake_ant}"\n', encoding="utf-8")
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--context", "."]), se.EXIT_EGRESS)
        # `./src/leak.py` normalizes to `src/leak.py` and exempts secret regex
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--context", ".", "--allow", "./src/leak.py"]), se.EXIT_OK)
        # `--allow "<brief>"` is forbidden from exempting secrets inside the brief!
        self.assertEqual(
            se.main(["estimate", "reader", f"My key {fake_ant}", "--context", "CLAUDE.md", "--allow", "<brief>"]),
            se.EXIT_EGRESS,
        )
        # Unicode escape `\u0040` in schema JSON is decoded and caught by egress scan
        bad_schema = self.root / "schema.json"
        bad_schema.write_text('{"type":"object","description":"contact secretperson\\u0040private.org"}', encoding="utf-8")
        self.assertEqual(
            se.main(["estimate", "extractor", "Extract.", "--context", "CLAUDE.md", "--schema", str(bad_schema)]),
            se.EXIT_EGRESS,
        )

    def test_session_egress_scan_redaction_and_multimodal_token_estimate(self):
        sess = self.root / "sess.json"
        sess.write_text(
            json.dumps([{"role": "user", "content": "Email secretperson@private.org"}]),
            encoding="utf-8",
        )
        self.assertEqual(se.main(["estimate", "reader", "Follow up", "--session", str(sess)]), se.EXIT_EGRESS)
        self.assertEqual(se.main(["estimate", "reader", "Follow up", "--session", str(sess), "--redact"]), se.EXIT_OK)

        # Multimodal base64 PDF in session should count pages*1100 tokens, NOT millions of base64 char tokens
        pdf_path = self.root / "doc.pdf"
        pdf_path.write_bytes(_tiny_compressed_pdf_bytes(b"CLEAN TEXT", page_count=4))
        att = cp.attachment(str(pdf_path))
        self.assertEqual(att.tokens, 4 * cp.TOKENS_PER_PDF_PAGE)
        mm_sess = self.root / "mm_sess.json"
        mm_sess.write_text(
            json.dumps([{"role": "user", "content": [att.part, {"type": "text", "text": "Read PDF"}]}]),
            encoding="utf-8",
        )
        self.assertLess(cp.estimate_message_tokens(json.loads(mm_sess.read_text())[0]), 6_000)

    def test_attachment_compressed_pdf_and_png_egress_scan_and_redact_refusal(self):
        dirty_pdf = self.root / "dirty.pdf"
        dirty_pdf.write_bytes(_tiny_compressed_pdf_bytes(b"Author: secretperson@private.org", page_count=2))
        self.assertEqual(se.main(["estimate", "seer", "Read scan", "--attach", str(dirty_pdf)]), se.EXIT_EGRESS)
        # Binary PDF cannot be redacted by `--redact`, so it MUST still block!
        self.assertEqual(se.main(["estimate", "seer", "Read scan", "--attach", str(dirty_pdf), "--redact"]), se.EXIT_EGRESS)

        dirty_png = self.root / "dirty.png"
        dirty_png.write_bytes(_tiny_png_bytes(("sk-ant-api03-" + ("a" * 32)).encode("ascii")))
        self.assertEqual(se.main(["estimate", "seer", "Read image", "--attach", str(dirty_png)]), se.EXIT_EGRESS)

    def test_dotenv_parsing_and_api_key_scrubbing_on_401(self):
        env_f = self.root / "test_secrets.env"
        env_f.write_text(
            'export SUBQ_API_KEY="subq_secret_from_file_1234567890" # inline comment\n',
            encoding="utf-8",
        )
        os.environ.pop("SUBQ_API_KEY", None)
        os.environ["SUBQ_ORCH_ENV_FILES"] = str(env_f)
        self.assertEqual(sc.load_api_key("subq"), "subq_secret_from_file_1234567890")

        self.state.chat_mode = "http401_echo_key"
        rc = se.main(["run", "reader", "Brief.", "--context", "CLAUDE.md", "--quiet"])
        self.assertEqual(rc, se.EXIT_API)
        failures_raw = se.failures_path().read_text(encoding="utf-8")
        self.assertNotIn("subq_secret_from_file_1234567890", failures_raw)
        self.assertIn("[REDACTED", failures_raw)

    # --- Savant Protocol, Streaming, Schema, Permissions & Citations ---

    def test_savant_run_strips_proxy_notice_sets_0600_perms_and_verifies_citations(self):
        out_md = self.root / "out.md"
        rc = se.main(["run", "reader", "Check inc.", "--context", ".", "--out", str(out_md), "--quiet"])
        self.assertEqual(rc, se.EXIT_OK)
        written = out_md.read_text(encoding="utf-8")
        self.assertNotIn("No reasoning for this answer was recorded.", written)
        self.assertIn("citations=1/1", written)
        mode = stat.S_IMODE(out_md.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(se.main(["verify", str(out_md)]), se.EXIT_OK)

    def test_retry_429_succeeds_and_midstream_drop_is_not_retried(self):
        self.state.fail_first_n = 1
        out_md = self.root / "retried.md"
        self.assertEqual(se.main(["run", "reader", "Brief.", "--context", ".", "--out", str(out_md), "--quiet"]), se.EXIT_OK)
        self.assertEqual(len(self.state.requests), 2)

        self.state.requests.clear()
        self.state.chat_mode = "drop_before_done"
        self.assertEqual(se.main(["run", "reader", "Brief.", "--context", ".", "--quiet"]), se.EXIT_API)
        # Never retry once stream started!
        self.assertEqual(len(self.state.requests), 1)

        self.state.chat_mode = "json200_error"
        self.assertEqual(se.main(["run", "reader", "Brief.", "--context", ".", "--quiet"]), se.EXIT_API)

    def test_extractor_schema_unnumbered_pack_and_json_validation(self):
        schema_p = self.root / "num_schema.json"
        schema_p.write_text(
            json.dumps({"type": "object", "properties": {"fn": {"type": "string"}}, "required": ["fn"]}),
            encoding="utf-8",
        )
        self.state.reply_text = '{"fn": "inc"}'
        out_json = self.root / "extracted.json"
        rc = se.main(["run", "extractor", "Extract fn name.", "--context", "src/app.py", "--schema", str(schema_p), "--out", str(out_json), "--quiet"])
        self.assertEqual(rc, se.EXIT_OK)
        _, sent_body = self.state.requests[-1]
        user_msg = sent_body["messages"][-1]["content"]
        self.assertNotIn("1| def inc", user_msg)
        self.assertEqual(json.loads(out_json.read_text(encoding="utf-8")), {"fn": "inc"})

        # Invalid JSON from model under --schema must fail with EXIT_API
        self.state.reply_text = "not json at all"
        self.assertEqual(
            se.main(["run", "extractor", "Extract.", "--context", "src/app.py", "--schema", str(schema_p), "--quiet"]),
            se.EXIT_API,
        )

    def test_all_citation_verdicts_dotdirs_fences_pipes_and_chained_ellipses(self):
        wf = self.work / ".github/workflows"
        wf.mkdir(parents=True)
        ci = wf / "ci.yml"
        ci.write_text("name: build | test\non: push\njobs:\n  unit: pytest\n", encoding="utf-8")
        pf = cp.PackedFile(str(ci.resolve()), ci.resolve(), ci.read_text(),
                           ct.hashlib.sha256(ci.read_bytes()).hexdigest(), ci.stat().st_size, 4)
        man = cp.manifest([pf])

        # 1. Dot-dir suffix + escaped pipe `\|` + chained `"A" ... "B"` + ignored fenced block + unquoted `located`
        ans_good = (
            'Verified pipe [.github/workflows/ci.yml:L1] "name: build \\| test" and '
            'chained [.github/workflows/ci.yml:L1-L4] "name: build" ... "unit: pytest" and '
            'located [.github/workflows/ci.yml:L2].\n'
            '```python\n# Ignored inside code block: [fake.py:L99] "nope"\n```\n'
        )
        summary, problems = ct.summarise(ct.check_answer(ans_good, man))
        self.assertEqual(summary, "2/2")
        self.assertEqual(problems, [])

        # 2. `misplaced` (L4 cited for L1 text), `out_of_range` (`end > len(lines)` L1-L99), `unknown_file`, and truncated inner quote
        checks_bad = {
            c.verdict
            for c in ct.check_answer(
                '[.github/workflows/ci.yml:L4] "name: build"\n'
                '[.github/workflows/ci.yml:L1-L99] "name: build"\n'
                '[nonexistent.py:L1] "hello"\n'
                '[.github/workflows/ci.yml:L1] "name: "BROKEN""\n',
                man,
            )
        }
        self.assertEqual(checks_bad, {"misplaced", "out_of_range", "unknown_file", "not_found"})

        # 3. `file_changed` when underlying file mutates after manifest
        ci.write_text("mutated\n", encoding="utf-8")
        summary_chg, probs_chg = ct.summarise(ct.check_answer('[.github/workflows/ci.yml:L1] "name: build"', man))
        self.assertEqual(summary_chg, "0/1")
        self.assertTrue(probs_chg[0].startswith("file_changed"))

    # --- SubQ Snap & CLI Diagnostics ---

    def test_snap_validation_duplicate_choices_and_failure_logging(self):
        self.assertEqual(se.main(["snap", "Pick", "--type", "choice", "--choices", "same,same", "--state", "hi"]), se.EXIT_USAGE)
        self.assertEqual(se.main(["estimate", "snap", "Wrong form"]), se.EXIT_USAGE)

        q_forbidden = self.root / "credentials.json"
        q_forbidden.write_text('{"q":{"type":"noul","instructions":"ok?"}}', encoding="utf-8")
        self.assertEqual(se.main(["snap", "--questions-file", str(q_forbidden), "--state", "hi"]), se.EXIT_EGRESS)

        self.state.chat_mode = "snap500"
        self.assertEqual(se.main(["snap", "Is ok?", "--state", "hi"]), se.EXIT_API)
        self.assertEqual(len(se.read_failures()), 1)

    def test_status_models_spend_and_failures_commands(self):
        self.assertEqual(se.main(["status"]), se.EXIT_OK)
        self.assertEqual(se.main(["models", "--refresh"]), se.EXIT_OK)
        self.assertEqual(se.main(["spend"]), se.EXIT_OK)
        self.assertEqual(se.main(["failures", "--last", "0"]), se.EXIT_OK)

    # --- Open Souls Mode: WorkingMemory, Artifex Maximus, State Transitions & Custom Blueprints ---

    def test_working_memory_immutability_regions_and_snap_projection(self):
        wm0 = soul_mod.WorkingMemory("Artifex Maximus")
        wm1 = wm0.with_region("core", soul_mod.Memory(role="system", content="Core soul"))
        wm2 = wm1.with_memory(soul_mod.Memory(role="user", content="Hello Bazaar"))
        wm3 = wm2.with_region("pack", soul_mod.Memory(role="user", content="<context_pack>" + ("x" * 900_000) + "</context_pack>"))
        self.assertEqual(len(wm0), 0)
        self.assertEqual(wm3.region_names, ["core", "pack", "default"])
        snap_proj = wm3.for_snap_state(max_tokens=20_000)
        self.assertIn("<snap_pack_projection", snap_proj)
        self.assertLess(len(snap_proj), 120_000)
        wm4 = wm3.without_regions("pack")
        self.assertNotIn("pack", wm4.region_names)

    def test_soul_artifex_maximus_turn_state_persistence_and_immediate_transition(self):
        self.state.reply_text = 'Craft requires ground truth [src/app.py:L2] "return x + 1".'
        soul_sess = self.root / "artifex_state.json"
        out_md = self.root / "soul_turn1.md"

        rc = se.main([
            "soul",
            "Inspect inc in src/app.py.",
            "--context", "src/app.py",
            "--soul-session", str(soul_sess),
            "--out", str(out_md),
            "--quiet",
        ])
        self.assertEqual(rc, se.EXIT_OK)
        self.assertTrue(soul_sess.exists())
        saved = json.loads(soul_sess.read_text(encoding="utf-8"))
        self.assertEqual(saved["invocation_count"], 1)
        self.assertEqual(saved["current_process"], "initial_process")
        self.assertIn("citations=1/1", out_md.read_text(encoding="utf-8"))

        # Trigger immediate `execute_now=True` defensive transition (`threatens_tamar` -> `shouts`)
        self.state.snap_overrides["threatens_tamar"] = {"type": "noul", "noul": 0.95}
        self.state.reply_text = "BACK OFF FROM TAMAR, THOU WORTHLESS MEATBAG OF BABYLON!"
        out_shout = self.root / "soul_shout.md"
        rc2 = se.main([
            "soul",
            "Creepy advance at the Bazaar",
            "--scene", "bazaar_synapp",
            "--soul-session", str(soul_sess),
            "--no-subprocesses",
            "--out", str(out_shout),
            "--quiet",
        ])
        self.assertEqual(rc2, se.EXIT_OK)
        self.assertIn("process=initial_process->shouts", out_shout.read_text(encoding="utf-8"))
        saved2 = json.loads(soul_sess.read_text(encoding="utf-8"))
        self.assertEqual(saved2["current_process"], "shouts")

        self.assertEqual(se.main(["soul-status", "--soul-session", str(soul_sess)]), se.EXIT_OK)
        self.assertEqual(se.main(["soul-reset", "--soul-session", str(soul_sess)]), se.EXIT_OK)
        self.assertFalse(soul_sess.exists())

    def test_custom_extensible_soul_blueprint_and_process_memory_reset(self):
        bp_file = self.root / "custom_scribe.py"
        bp_file.write_text(
            "import soul_engine as se\n"
            "probe_step = se.create_cognitive_step(\n"
            "    command=lambda wm, q: f'Synthesize note for {q}',\n"
            "    step_name='synthesizeNote',\n"
            "    effort='low',\n"
            ")\n"
            "def p_one(ctx, wm):\n"
            "    cnt = ctx.use_process_memory('turns', 0)\n"
            "    cnt.current += 1\n"
            "    wm, ok = se.mental_query(wm, 'Advance to p_two?', ctx=ctx)\n"
            "    wm, note = probe_step(wm, ctx.perception.content, ctx=ctx)\n"
            "    wm, _ = se.external_dialog(wm, f'Speak: {note}', ctx=ctx, effort='low')\n"
            "    return (wm, 'p_two') if ok else wm\n"
            "def p_two(ctx, wm):\n"
            "    wm, _ = se.external_dialog(wm, 'In p_two.', ctx=ctx, effort='low')\n"
            "    return wm, 'p_one'\n"
            "BLUEPRINT = se.SoulBlueprint(\n"
            "    name='Minoan Scribe',\n"
            "    initial_process='p_one',\n"
            "    personality_markdown='# Minoan Scribe',\n"
            "    processes={'p_one': p_one, 'p_two': p_two},\n"
            ")\n",
            encoding="utf-8",
        )
        self.state.snap_overrides["query"] = {"type": "noul", "noul": 0.90}
        self.state.reply_text = "Tablet HT 13 accounted."
        sess = self.root / "scribe.json"
        rc = se.main(["soul", "Read HT 13", "--blueprint", str(bp_file), "--soul-session", str(sess), "--quiet"])
        self.assertEqual(rc, se.EXIT_OK)
        st = json.loads(sess.read_text(encoding="utf-8"))
        self.assertEqual(st["current_process"], "p_two")
        # `useProcessMemory` for `p_one` MUST have been cleared upon transitioning `p_one -> p_two`!
        self.assertNotIn("p_one", st.get("process_memory", {}))

    def test_redacted_null_reasoning_chunks_pack_order_proxy_warning_and_in_memory_citations(self):
        # 1. SubQ redacted `{"reasoning": null}` chunks + `rt1.0...` signature counted, excluding trailing finish chunk
        body = sc.build_savant_body("subq-savant-1.4", [{"role": "user", "content": "hi"}], effort="low", max_tokens=256)
        res = sc.chat(body, "subq_test_dummy_token_for_local_stub_12345", route="subq", timeout=30)
        self.assertEqual(res.timing["reasoning_chunks"], 3)
        self.assertIsNotNone(res.timing["first_reasoning_s"])
        self.assertIsNotNone(res.timing["reasoning_signature_s"])

        # 2. `--pack-order size-desc` places largest non-doc files ahead of small files (keeping CLAUDE.md first)
        (self.work / "src/a_small.txt").write_text("small\n", encoding="utf-8")
        (self.work / "src/z_huge.json").write_text("x" * 5000 + "\n", encoding="utf-8")
        by_path, _ = cp.collect([str(self.work)], order="path")
        by_size, _ = cp.collect([str(self.work)], order="size-desc")
        self.assertEqual(by_path[0].path, "CLAUDE.md")
        self.assertEqual(by_size[0].path, "CLAUDE.md")
        self.assertEqual(by_size[1].path, "src/z_huge.json")

        # 3. Proxy ceiling warnings fire on subq for >=1.5M input tokens at high/max effort and --timeout > 1800
        warns_hi = se._proxy_ceiling_warnings("subq", 2_000_000, "high", 2400.0)
        self.assertEqual(len(warns_hi), 2)
        self.assertTrue(any("--reasoning low" in w for w in warns_hi))
        self.assertTrue(any("1,800s" in w for w in warns_hi))
        self.assertEqual(se._proxy_ceiling_warnings("subq", 2_000_000, "low", 900.0), [])
        self.assertEqual(se._proxy_ceiling_warnings("baseten", 2_000_000, "high", 2400.0), [])

        # 4. In-memory citation check verifies against packed snapshot even if file mutates on disk mid-run,
        #    while standalone disk-based verification (`packed_files=None`) still reports `file_changed`.
        files, _ = cp.collect([str(self.work / "src/app.py")])
        man = cp.manifest(files)
        (self.work / "src/app.py").write_text("def inc(x):\n    return x + 999\n", encoding="utf-8")
        ans = 'Checked [src/app.py:L2] "return x + 1"'
        mem_summary, mem_probs = ct.summarise(ct.check_answer(ans, man, packed_files=files))
        disk_summary, disk_probs = ct.summarise(ct.check_answer(ans, man))
        self.assertEqual(mem_summary, "1/1")
        self.assertEqual(mem_probs, [])
        self.assertEqual(disk_summary, "0/1")
        self.assertTrue(disk_probs[0].startswith("file_changed"))


if __name__ == "__main__":
    unittest.main()
