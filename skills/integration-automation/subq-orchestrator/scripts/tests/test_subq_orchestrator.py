"""Comprehensive offline unit and stub-server tests for subq-orchestrator ($0 spend)."""
from __future__ import annotations

import datetime as dt
import http.server
import json
import os
import stat
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import citations as ct  # noqa: E402
import codex_runner as cr  # noqa: E402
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
        self.headers_seen: list[dict[str, str]] = []
        self.chat_mode = "ok"
        self.fail_first_n = 0
        self.served_model = "subquadratic/subq-savant-1.5"
        self.snap_served_model = "subquadratic/subq-snap-1.3-20261216"
        self.reply_text = '## Answer\nVerified claim [src/app.py:L2] "return x + 1".\n\nNo reasoning for this answer was recorded.'
        self.finish_reason = "stop"
        self.cached_tokens = 120
        self.snap_overrides: dict[str, dict] = {}
        self.usage_cost: float | None = None
        self.snap_usage_cost: float | None = None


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
                    {
                        "id": "subquadratic/subq-savant-1.5",
                        "object": "model",
                        "context_length": 4194304,
                        "pricing": {"prompt": "0.00000005", "completion": "0.00000025", "input_cache_read": "0.000000005"},
                        "top_provider": {"max_completion_tokens": 32768},
                    },
                    {"id": "subquadratic/subq-snap-1.3", "object": "model"},
                    {"id": "unrelated/noise-model", "object": "model"},
                    {"id": "subq-savant-1.5", "object": "model"},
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
        self.state.headers_seen.append({k.lower(): v for k, v in self.headers.items()})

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

            usage_obj = {
                "prompt_tokens": 200,
                "completion_tokens": 45,
                "total_tokens": 245,
                "prompt_tokens_details": {"cached_tokens": self.state.cached_tokens},
                "completion_tokens_details": {"reasoning_tokens": 30},
            }
            if self.state.usage_cost is not None:
                usage_obj["cost"] = self.state.usage_cost
            chunks = [
                {
                    "id": "chatcmpl-stub",
                    "model": self.state.served_model,
                    "provider": "Subquadratic",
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
                    "usage": usage_obj,
                },
            ]
            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return

        if self.path in ("/v1/systemone", "/v1/decisions"):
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
            snap_usage = {"input_tokens": 150, "output_tokens": 0}
            if self.state.snap_usage_cost is not None:
                snap_usage["cost"] = self.state.snap_usage_cost
            resp = {
                "model": self.state.snap_served_model,
                "answers": answers,
                "usage": snap_usage,
                "id": "gen-dec-stub-789",
            }
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if self.path == "/v1/systemone":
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
        for k in ("OPENROUTER_API_KEY", "SUBQ_API_KEY", "SUBQUADRATIC_API_KEY", "BASETEN_API_KEY", "ANYROUTER_API_KEY"):
            os.environ.pop(k, None)
        os.environ["OPENROUTER_BASE_URL"] = f"http://127.0.0.1:{self.port}/v1"
        os.environ["SUBQ_BASE_URL"] = f"http://127.0.0.1:{self.port}/v1"
        os.environ["BASETEN_BASE_URL"] = f"http://127.0.0.1:{self.port}/v1"
        os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-test_dummy_token_for_local_stub_1234567890"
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
            'export OPENROUTER_API_KEY="sk-or-v1-secret_from_file_12345678901234567890" # inline comment\n'
            'export SUBQ_API_KEY="subq_secret_from_file_1234567890" # inline comment\n',
            encoding="utf-8",
        )
        os.environ.pop("OPENROUTER_API_KEY", None)
        os.environ.pop("SUBQ_API_KEY", None)
        os.environ.pop("SUBQUADRATIC_API_KEY", None)
        os.environ["SUBQ_ORCH_ENV_FILES"] = str(env_f)
        self.assertEqual(sc.load_api_key("openrouter"), "sk-or-v1-secret_from_file_12345678901234567890")
        self.assertEqual(sc.load_api_key("subq"), "subq_secret_from_file_1234567890")

        self.state.chat_mode = "http401_echo_key"
        rc = se.main(["run", "reader", "Brief.", "--context", "CLAUDE.md", "--quiet"])
        self.assertEqual(rc, se.EXIT_API)
        failures_raw = se.failures_path().read_text(encoding="utf-8")
        self.assertNotIn("sk-or-v1-secret_from_file_12345678901234567890", failures_raw)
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
        body = sc.build_savant_body("subq-savant-1.5", [{"role": "user", "content": "hi"}], effort="low", max_tokens=256, route="subq")
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertNotIn("reasoning", body)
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

        # 3. Route ceiling warnings: OpenRouter 32K cap + SubQ ~1,800s proxy ceiling
        warns_or = se._proxy_ceiling_warnings("openrouter", 100_000, "max", 900.0)
        self.assertEqual(len(warns_or), 1)
        self.assertIn("32,768", warns_or[0])
        self.assertEqual(se._proxy_ceiling_warnings("openrouter", 100_000, "medium", 900.0), [])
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

    def test_openrouter_default_savant_1_5_pdf_plugins_live_pricing_and_snap_1_3_decisions(self):
        # 1. Default route prefers openrouter over subq when both keys are set, sending Savant 1.5 + native PDF plugin
        pdf_path = self.root / "clean.pdf"
        pdf_path.write_bytes(_tiny_compressed_pdf_bytes(b"MINOAN TABLET", page_count=2))
        self.state.usage_cost = 0.000012
        out_md = self.root / "or_savant.md"
        rc = se.main([
            "run", "seer", "Transcribe PDF.",
            "--context", "src/app.py",
            "--attach", str(pdf_path),
            "--reasoning", "medium",
            "--out", str(out_md),
            "--quiet",
        ])
        self.assertEqual(rc, se.EXIT_OK)
        path_sent, body_sent = self.state.requests[-1]
        hdrs_sent = self.state.headers_seen[-1]
        self.assertEqual(path_sent, "/v1/chat/completions")
        self.assertEqual(body_sent["model"], "subquadratic/subq-savant-1.5")
        self.assertEqual(body_sent["reasoning"], {"effort": "medium"})
        self.assertNotIn("reasoning_effort", body_sent)
        self.assertEqual(body_sent["provider"], {"data_collection": "deny"})
        self.assertEqual(body_sent["plugins"], [{"id": "file-parser", "pdf": {"engine": "native"}}])
        self.assertLessEqual(body_sent["max_tokens"], 32_768)
        self.assertEqual(hdrs_sent.get("x-title"), "subq-orchestrator")
        written = out_md.read_text(encoding="utf-8")
        self.assertIn("route=openrouter", written)
        self.assertIn("requested=subquadratic/subq-savant-1.5", written)
        self.assertIn("cost=$0.000012", written)

        # 2. Explicit savant-1.4 is rejected on openrouter (only Savant 1.5 is hosted on OpenRouter)
        self.assertEqual(
            se.main(["estimate", "reader", "Check.", "--context", "src/app.py", "--model", "savant-1.4"]),
            se.EXIT_USAGE,
        )
        # Explicit --via subq still works for savant-1.4 and uses /v1/systemone for Snap
        self.state.served_model = "subq-savant-1.4"
        self.assertEqual(
            se.main(["run", "reader", "Check.", "--context", "src/app.py", "--via", "subq", "--model", "savant-1.4", "--quiet"]),
            se.EXIT_OK,
        )
        self.assertEqual(self.state.requests[-1][1]["model"], "subq-savant-1.4")
        self.assertEqual(self.state.requests[-1][1]["reasoning_effort"], "high")
        self.state.served_model = "subquadratic/subq-savant-1.5"

        # 3. OpenRouter /models cache overlays live promo pricing ($0.05/M in, $0.005/M cached, $0.25/M out)
        sc.fetch_models("openrouter", force=True)
        resolved = sc.resolve_model("savant", "openrouter")
        self.assertAlmostEqual(resolved["price_in"], 0.05 / 1e6)
        self.assertAlmostEqual(resolved["price_cached"], 0.005 / 1e6)
        self.assertAlmostEqual(resolved["price_out"], 0.25 / 1e6)
        self.assertEqual(resolved["max_completion_tokens"], 32_768)

        # 4. OpenRouter Snap 1.3 posts to /v1/decisions with data_collection=deny, accepts 256 questions, uses body `id`, and honors `usage.cost`
        self.state.snap_usage_cost = 0.000003
        snap_out = self.root / "snap_or.json"
        rc_snap = se.main(["snap", "Is inc clean?", "--context", "src/app.py", "--out", str(snap_out)])
        self.assertEqual(rc_snap, se.EXIT_OK)
        snap_path, snap_body = self.state.requests[-1]
        self.assertEqual(snap_path, "/v1/decisions")
        self.assertEqual(snap_body["model"], "subquadratic/subq-snap-1.3")
        self.assertEqual(snap_body["provider"], {"data_collection": "deny"})
        snap_saved = json.loads(snap_out.read_text(encoding="utf-8"))
        self.assertEqual(snap_saved["request_id"], "gen-dec-stub-789")
        self.assertAlmostEqual(snap_saved["cost"], 0.000003)

        # Direct `--via subq` Snap still hits /v1/systemone, omits OpenRouter provider block, and captures x-request-id
        self.state.snap_served_model = "subq-snap-latest"
        self.state.snap_usage_cost = None
        snap_subq = self.root / "snap_subq.json"
        self.assertEqual(se.main(["snap", "Is inc clean?", "--via", "subq", "--context", "src/app.py", "--out", str(snap_subq)]), se.EXIT_OK)
        subq_path, subq_body = self.state.requests[-1]
        self.assertEqual(subq_path, "/v1/systemone")
        self.assertNotIn("provider", subq_body)
        self.assertEqual(json.loads(snap_subq.read_text(encoding="utf-8"))["request_id"], "req_snap_456")
        self.state.snap_served_model = "subquadratic/subq-snap-1.3-20261216"

        # 257 questions rejected, 256 accepted
        q_file_257 = self.root / "q257.json"
        q_file_257.write_text(json.dumps({f"q{i}": {"type": "noul", "instructions": "ok?"} for i in range(257)}), encoding="utf-8")
        self.assertEqual(se.main(["snap", "--questions-file", str(q_file_257), "--state", "hi", "--estimate"]), se.EXIT_USAGE)
        q_file_256 = self.root / "q256.json"
        q_file_256.write_text(json.dumps({f"q{i}": {"type": "noul", "instructions": "ok?"} for i in range(256)}), encoding="utf-8")
        self.assertEqual(se.main(["snap", "--questions-file", str(q_file_256), "--state", "hi", "--estimate"]), se.EXIT_OK)

    def test_review_hardening_session_pdf_egress_fallback_soul_ledger_and_exit_codes(self):
        # 1. Session-embedded dirty PDF is caught by egress guard even with --redact
        dirty_pdf = self.root / "sess_dirty.pdf"
        dirty_pdf.write_bytes(_tiny_compressed_pdf_bytes(b"secretperson@private.org", page_count=1))
        att_dirty = cp.attachment(str(dirty_pdf))
        dirty_sess = self.root / "dirty_pdf_sess.json"
        dirty_sess.write_text(json.dumps([{"role": "user", "content": [att_dirty.part, {"type": "text", "text": "read"}]}]), encoding="utf-8")
        self.assertEqual(se.main(["estimate", "reader", "Follow up", "--session", str(dirty_sess)]), se.EXIT_EGRESS)
        self.assertEqual(se.main(["estimate", "reader", "Follow up", "--session", str(dirty_sess), "--redact"]), se.EXIT_EGRESS)

        # Clean multi-turn PDF session preserves native PDF plugin on OpenRouter and is rejected on baseten
        clean_pdf = self.root / "sess_clean.pdf"
        clean_pdf.write_bytes(_tiny_compressed_pdf_bytes(b"CLEAN RECORD", page_count=1))
        att_clean = cp.attachment(str(clean_pdf))
        clean_sess = self.root / "clean_pdf_sess.json"
        clean_sess.write_text(json.dumps([{"role": "user", "content": [att_clean.part, {"type": "text", "text": "turn1"}]}]), encoding="utf-8")
        self.assertEqual(se.main(["run", "reader", "Turn 2", "--session", str(clean_sess), "--quiet"]), se.EXIT_OK)
        self.assertEqual(self.state.requests[-1][1]["plugins"], [{"id": "file-parser", "pdf": {"engine": "native"}}])
        self.assertEqual(se.main(["estimate", "reader", "Turn 2", "--session", str(clean_sess), "--via", "baseten"]), se.EXIT_USAGE)

        # 2. Automatic fallback to `subq` when OPENROUTER_API_KEY is unset; baseten rejects snap & soul
        saved_or_key = os.environ.pop("OPENROUTER_API_KEY", None)
        try:
            self.assertEqual(sc.select_route(None), "subq")
            self.assertEqual(se.main(["snap", "ok?", "--state", "x", "--via", "baseten"]), se.EXIT_USAGE)
            self.assertEqual(se.main(["soul", "hi", "--via", "baseten"]), se.EXIT_USAGE)
        finally:
            if saved_or_key is not None:
                os.environ["OPENROUTER_API_KEY"] = saved_or_key

        # 3. `--reasoning none` -> EXIT_USAGE, finish_reason=length -> EXIT_EMPTY, wrong model -> EXIT_MODEL
        self.assertEqual(se.main(["estimate", "reader", "Brief.", "--context", "src/app.py", "--reasoning", "none"]), se.EXIT_USAGE)
        self.state.finish_reason = "length"
        self.assertEqual(se.main(["run", "reader", "Brief.", "--context", "src/app.py", "--quiet"]), se.EXIT_EMPTY)
        self.state.finish_reason = "stop"
        self.state.served_model = "othervendor/unrelated-model"
        self.assertEqual(se.main(["run", "reader", "Brief.", "--context", "src/app.py", "--quiet"]), se.EXIT_MODEL)
        self.state.served_model = "subquadratic/subq-savant-1.5"

        # 4. Soul mode: OpenRouter wire protocol, auto-effort capped below `max` on OpenRouter, speaker/soul-file egress, & mid-turn spend logging
        self.assertEqual(se.main(["soul", "hi", "--speaker", "secretperson@private.org", "--estimate"]), se.EXIT_EGRESS)
        bad_soul_file = self.root / ".env"
        bad_soul_file.write_text("SECRET=1\n", encoding="utf-8")
        self.assertEqual(se.main(["soul", "hi", "--soul-file", str(bad_soul_file), "--estimate"]), se.EXIT_EGRESS)

        self.state.requests.clear()
        self.state.snap_overrides["complexity"] = {"type": "score", "score": 2.0, "legend": {}, "probabilities": {}, "confidence": 0.99}
        self.state.reply_text = "Crafted response."
        soul_sess = self.root / "or_soul.json"
        self.assertEqual(se.main(["soul", "Deep architecture question", "--no-subprocesses", "--soul-session", str(soul_sess), "--quiet"]), se.EXIT_OK)
        snap_reqs = [(p, b) for p, b in self.state.requests if p == "/v1/decisions"]
        chat_reqs = [(p, b) for p, b in self.state.requests if p == "/v1/chat/completions"]
        self.assertGreaterEqual(len(snap_reqs), 1)
        self.assertEqual(snap_reqs[0][1]["provider"], {"data_collection": "deny"})
        self.assertGreaterEqual(len(chat_reqs), 2)
        self.assertEqual(chat_reqs[-1][1]["model"], "subquadratic/subq-savant-1.5")
        self.assertEqual(chat_reqs[-1][1]["reasoning"]["effort"], "high")  # capped below `max` on OpenRouter!

        # Mid-turn failure in soul mode still records partial Snap/Savant spend to ledger.jsonl
        before_entries = len(se.read_ledger())
        self.state.finish_reason = "length"
        rc_fail = se.main(["soul", "Trigger mid-turn truncation", "--no-subprocesses", "--soul-session", str(soul_sess), "--quiet"])
        self.state.finish_reason = "stop"
        self.assertEqual(rc_fail, se.EXIT_API)
        after_entries = se.read_ledger()
        self.assertEqual(len(after_entries), before_entries + 1)
        self.assertGreater(after_entries[-1]["cost"], 0.0)

        # 5. OpenRouter key regex matches underscore/hyphen variants
        fake_or = "sk-or-v1-abc_def-12345678901234567890"
        self.assertTrue(any(f.kind == "OpenRouter key" for f in cp.scan([("t.txt", fake_or)], [])))

    def test_codex_subcommand_catalog_argv_events_citations_egress_and_spend(self):
        # Build a self-contained stub `codex` executable that logs its argv/env and emits real Codex JSONL events.
        record_file = self.root / "codex_call.json"
        fake_codex = self.root / "fake_codex.py"
        fake_codex.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('codex-cli 0.180.0-stub')\n"
            "    sys.exit(0)\n"
            "if args == ['debug', 'models', '--bundled']:\n"
            "    print(json.dumps({'models': [{'slug': 'gpt-6.3-astra', 'context_window': 1000000, 'service_tiers': ['priority'], 'apply_patch_tool_type': 'freeform'}]}))\n"
            "    sys.exit(0)\n"
            f"Path({str(record_file)!r}).write_text(json.dumps({{'argv': args, 'has_or_key': bool(os.environ.get('OPENROUTER_API_KEY')), 'has_subq_key': bool(os.environ.get('SUBQ_API_KEY'))}}), encoding='utf-8')\n"
            "mode = os.environ.get('FAKE_CODEX_MODE', 'ok')\n"
            "out_path = None\n"
            "for i, a in enumerate(args):\n"
            "    if a == '-o' and i + 1 < len(args):\n"
            "        out_path = Path(args[i + 1])\n"
            "if mode == 'fail':\n"
            "    k = os.environ.get('OPENROUTER_API_KEY', '')\n"
            "    print(json.dumps({'type': 'turn.failed', 'error': {'message': f'bad auth {k}'}}))\n"
            "    sys.exit(1)\n"
            "answer = 'Verified via Codex [src/app.py:L2] \"return x + 1\".'\n"
            "if out_path:\n"
            "    out_path.write_text(answer, encoding='utf-8')\n"
            "print('2026-12-25 INFO non-json stderr/pty banner')\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 'thr_stub_001'}))\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'pytest -q'}}))\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'file_change', 'changes': [{'path': 'src/app.py'}]}}))\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': answer}}))\n"
            "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 15000, 'cached_input_tokens': 10000, 'output_tokens': 120, 'reasoning_output_tokens': 40}}))\n",
            encoding="utf-8",
        )
        fake_codex.chmod(0o755)
        os.environ["SUBQ_ORCH_CODEX_BIN"] = str(fake_codex)
        os.environ["SUBQ_ORCH_NO_PTY"] = "1"

        # 1. Estimate & validation checks
        self.assertEqual(se.main(["codex", "reviewer", "Audit src/app.py.", "--estimate"]), se.EXIT_OK)
        self.assertEqual(se.main(["codex", "reviewer", "Bad route.", "--via", "baseten"]), se.EXIT_USAGE)
        self.assertEqual(se.main(["codex", "reviewer", "Search on OR.", "--search"]), se.EXIT_USAGE)
        pdf_path = self.root / "nope.pdf"
        pdf_path.write_bytes(_tiny_compressed_pdf_bytes(b"PDF", page_count=1))
        self.assertEqual(se.main(["codex", "seer", "Read pdf.", "--attach", str(pdf_path)]), se.EXIT_USAGE)

        # Egress blocks denied email in AGENTS.md and secrets in brief
        agents_md = self.work / "AGENTS.md"
        agents_md.write_text("Contact secretperson@private.org\n", encoding="utf-8")
        self.assertEqual(se.main(["codex", "reviewer", "Check.", "--estimate"]), se.EXIT_EGRESS)
        agents_md.unlink()

        # 2. Full OpenRouter `codex` run with image attachment, focus path, 4M catalog, citation check, and ledger entry
        img = self.root / "shot.png"
        img.write_bytes(_tiny_png_bytes(b"clean"))
        out_md = self.root / "codex_out.md"
        rc = se.main([
            "codex", "reviewer", "Audit inc.",
            "--context", "src/app.py",
            "--attach", str(img),
            "--out", str(out_md),
            "--quiet",
        ])
        self.assertEqual(rc, se.EXIT_OK)
        rec = json.loads(record_file.read_text(encoding="utf-8"))
        argv = rec["argv"]
        self.assertTrue(rec["has_or_key"])
        self.assertIn("--ignore-user-config", argv)
        self.assertNotIn("--ephemeral", argv)  # sessions persist by default
        self.assertIn("tool_output_token_limit=2500", argv)
        self.assertIn('approval_policy="never"', argv)
        self.assertIn('model_providers.openrouter.wire_api="responses"', argv)
        self.assertIn('model_providers.openrouter.http_headers={ "X-Title" = "subq-orchestrator" }', argv)
        self.assertEqual(argv[argv.index("-m") + 1], "subquadratic/subq-savant-1.5")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")  # default balanced medium on OpenRouter
        self.assertEqual(argv[argv.index("-s") + 1], "read-only")
        self.assertLess(argv.index("-i"), argv.index("--"))

        # Explicit --ephemeral passes --ephemeral, and rejects --max-usd / --resume combinations
        self.assertEqual(se.main(["codex", "reviewer", "Ephemeral probe.", "--ephemeral", "--quiet"]), se.EXIT_OK)
        self.assertIn("--ephemeral", json.loads(record_file.read_text(encoding="utf-8"))["argv"])
        self.assertEqual(se.main(["codex", "reviewer", "Bad combo.", "--ephemeral", "--max-usd", "0.50"]), se.EXIT_USAGE)
        self.assertEqual(se.main(["codex", "reviewer", "Bad combo.", "--ephemeral", "--resume", "thr_01"]), se.EXIT_USAGE)

        # Verify generated 4M catalog has 0o600 permissions and 4,194,304 context window
        cat_arg = next(a for a in argv if a.startswith("model_catalog_json="))
        cat_file = Path(json.loads(cat_arg.split("=", 1)[1]))
        self.assertEqual(stat.S_IMODE(cat_file.stat().st_mode), 0o600)
        cat_data = json.loads(cat_file.read_text(encoding="utf-8"))
        self.assertEqual(cat_data["models"][0]["context_window"], 4_194_304)
        self.assertIsNone(cat_data["models"][0]["apply_patch_tool_type"])

        written = out_md.read_text(encoding="utf-8")
        self.assertIn("<!-- codex-exec: status=ok route=openrouter model=subquadratic/subq-savant-1.5", written)
        self.assertIn("turns=1 commands=1", written)
        self.assertIn("citations=1/1", written)
        self.assertEqual(se.read_ledger()[-1]["kind"], "codex")

        # 3. `builder` defaults to workspace-write, `--via subq --search` passes live web search
        rc_b = se.main(["codex", "builder", "Edit inc.", "--via", "subq", "--search", "--quiet"])
        self.assertEqual(rc_b, se.EXIT_OK)
        rec_b = json.loads(record_file.read_text(encoding="utf-8"))
        self.assertEqual(rec_b["argv"][rec_b["argv"].index("-s") + 1], "workspace-write")
        self.assertIn("--web-search", rec_b["argv"])
        self.assertEqual(rec_b["argv"][rec_b["argv"].index("-m") + 1], "subq-savant-1.5")

        # 4. Failure path scrubs API key and records failure (clean up env var afterwards)
        os.environ["FAKE_CODEX_MODE"] = "fail"
        try:
            rc_f = se.main(["codex", "reviewer", "Trigger fail.", "--quiet"])
        finally:
            os.environ.pop("FAKE_CODEX_MODE", None)
        self.assertEqual(rc_f, se.EXIT_API)
        fail_raw = se.failures_path().read_text(encoding="utf-8")
        self.assertNotIn(os.environ["OPENROUTER_API_KEY"], fail_raw)
        self.assertIn("[REDACTED", fail_raw)

        # 5. Adversarial hardening checks from code review:
        # 5a. `verify <out_md>` works cleanly on Codex output!
        self.assertEqual(se.main(["verify", str(out_md)]), se.EXIT_OK)

        # 5b. macOS `^D\x08\x08` prefix on line-1 JSONL + transient `error` recovery + multi-turn usage summation
        pty_jsonl = (
            '^D\x08\x08{"type":"thread.started","thread_id":"thr_pty_01"}\n'
            '{"type":"error","message":"Reconnecting... 1/5"}\n'
            '{"type":"turn.completed","usage":{"input_tokens":1000,"cached_input_tokens":0,"output_tokens":50,"reasoning_output_tokens":10}}\n'
            '{"type":"turn.completed","usage":{"input_tokens":1200,"cached_input_tokens":900,"output_tokens":70,"reasoning_output_tokens":20}}\n'
        )
        parsed_pty, _ = cr._parse_jsonl_output(pty_jsonl, "dummykey")
        self.assertEqual(parsed_pty.thread_id, "thr_pty_01")
        self.assertEqual(parsed_pty.turns, 2)
        self.assertEqual(parsed_pty.input_tokens, 2200)
        self.assertEqual(parsed_pty.cached_input_tokens, 900)
        self.assertEqual(parsed_pty.output_tokens, 120)
        self.assertEqual(parsed_pty.error, "")  # recovered transient error must not fail the run!

        # 5c. Empty turn.failed `{}` must not stringify to "None"; DEL U+007F escaped cleanly in TOML
        parsed_fail, _ = cr._parse_jsonl_output('{"type":"turn.failed","error":{}}\n', "dummykey")
        self.assertEqual(parsed_fail.error, "codex turn failed")
        import tomllib
        self.assertEqual(tomllib.loads(f"v = {cr._toml_str('a\x7fb')}")["v"], "a\x7fb")

        # 5d. Hallucinated citation does NOT silently pass as `0/0`; absolute path & backtick path verify `1/1`
        fake_ans = 'Hallucinated [nonexistent.py:L1] "ghost quote".'
        man_empty = se._workspace_manifest_for_citations(fake_ans, self.work)
        c_sum, c_probs = ct.summarise(ct.check_answer(fake_ans, man_empty))
        self.assertEqual(c_sum, "0/1")
        self.assertTrue(c_probs and c_probs[0].startswith("unknown_file"))

        abs_app = str((self.work / "src/app.py").resolve())
        abs_ans = f'Exact [{abs_app}:L2] "return x + 1" and backtick [`src/app.py`:L1] "def inc".'
        man_abs = se._workspace_manifest_for_citations(abs_ans, self.work)
        abs_sum, abs_probs = ct.summarise(ct.check_answer(abs_ans, man_abs))
        self.assertEqual(abs_sum, "2/2")
        self.assertEqual(abs_probs, [])

        # 5e. `--worktree --sandbox read-only` rejected, `--max-turns-est 0` rejected, `--cd != CWD` resolves `--context`
        self.assertEqual(se.main(["codex", "builder", "Hi.", "--worktree", "--sandbox", "read-only", "--estimate"]), se.EXIT_USAGE)
        self.assertEqual(se.main(["codex", "reviewer", "Hi.", "--max-turns-est", "0", "--estimate"]), se.EXIT_USAGE)
        os.chdir(self.root)
        try:
            self.assertEqual(se.main(["codex", "reviewer", "Hi.", "--cd", str(self.work), "--context", "src/app.py", "--estimate"]), se.EXIT_OK)
        finally:
            os.chdir(self.work)

        # 5f. TimeoutExpired preserves partial usage and logs cost (using real PTY, without SUBQ_ORCH_NO_PTY!)
        slow_codex = self.root / "slow_codex.py"
        slow_codex.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys, time\n"
            "if sys.argv[1:] == ['--version']:\n"
            "    print('codex-cli 0.180.0-slow'); sys.exit(0)\n"
            "if sys.argv[1:] == ['debug', 'models', '--bundled']:\n"
            "    print(json.dumps({'models': [{'slug': 'gpt-6.3-astra'}]})); sys.exit(0)\n"
            "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 5000, 'cached_input_tokens': 0, 'output_tokens': 100, 'reasoning_output_tokens': 20}}), flush=True)\n"
            "time.sleep(5)\n",
            encoding="utf-8",
        )
        slow_codex.chmod(0o755)
        os.environ["SUBQ_ORCH_CODEX_BIN"] = str(slow_codex)
        os.environ.pop("SUBQ_ORCH_NO_PTY", None)
        try:
            res_to = cr.run_codex_savant(
                prompt="Slow test",
                model_id="subquadratic/subq-savant-1.5",
                route="openrouter",
                effort="low",
                api_key="sk-or-v1-test",
                developer_instructions="test",
                workdir=self.work,
                timeout=1.2,
                binary=str(slow_codex),
            )
        finally:
            os.environ["SUBQ_ORCH_NO_PTY"] = "1"
        self.assertEqual(res_to.returncode, 124)
        self.assertEqual(res_to.turns, 1)
        self.assertEqual(res_to.input_tokens, 5000)
        self.assertEqual(res_to.output_tokens, 100)

    def test_codex_live_max_usd_cap_stopped_ledger_sigterm_and_resume_delta(self):
        sessions_dir = self.root / "codex_sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True)
        record_file = self.root / "cap_codex_calls.jsonl"
        cap_codex = self.root / "cap_codex.py"
        cap_codex.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('codex-cli 0.180.0-capstub'); sys.exit(0)\n"
            "if args == ['debug', 'models', '--bundled']:\n"
            "    print(json.dumps({'models': [{'slug': 'gpt-6.3-astra'}]})); sys.exit(0)\n"
            f"with open({str(record_file)!r}, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps(args) + '\\n')\n"
            "sess_root = Path(os.environ['SUBQ_ORCH_CODEX_SESSIONS_DIR']) / '2026' / '12' / '25'\n"
            "sess_root.mkdir(parents=True, exist_ok=True)\n"
            "out_path = None\n"
            "for i, a in enumerate(args):\n"
            "    if a == '-o' and i + 1 < len(args):\n"
            "        out_path = Path(args[i + 1])\n"
            "is_resume = 'resume' in args\n"
            "tid = os.environ.get('STUB_TID', 'thr_cap_001')\n"
            "log_file = sess_root / f'rollout-2026-12-25-{tid}.jsonl'\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': tid}), flush=True)\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'ls -la'}}), flush=True)\n"
            "mode = os.environ.get('STUB_CAP_MODE', 'exceed')\n"
            "if is_resume:\n"
            "    # Append small incremental usage (+20K in, +15K cached, +20K out => ~$0.0107 at SubQ list rates)\n"
            "    prev = {'input_tokens': 0, 'cached_input_tokens': 0, 'output_tokens': 0, 'reasoning_output_tokens': 0}\n"
            "    if log_file.exists():\n"
            "        for ln in log_file.read_text(encoding='utf-8').splitlines():\n"
            "            if '\"token_count\"' in ln:\n"
            "                prev = json.loads(ln)['payload']['info']['total_token_usage']\n"
            "    nxt = {\n"
            "        'input_tokens': prev['input_tokens'] + 20000,\n"
            "        'cached_input_tokens': prev['cached_input_tokens'] + 15000,\n"
            "        'output_tokens': prev['output_tokens'] + 20000,\n"
            "        'reasoning_output_tokens': prev['reasoning_output_tokens'] + 5000,\n"
            "    }\n"
            "    with log_file.open('a', encoding='utf-8') as lf:\n"
            "        lf.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': nxt, 'last_token_usage': {'input_tokens': 120000}}}}) + '\\n')\n"
            "    ans = 'Resumed and finished [src/app.py:L2] \"return x + 1\".'\n"
            "    if out_path: out_path.write_text(ans, encoding='utf-8')\n"
            "    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': ans}}), flush=True)\n"
            "    print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 20000, 'cached_input_tokens': 15000, 'output_tokens': 20000, 'reasoning_output_tokens': 5000}}), flush=True)\n"
            "    sys.exit(0)\n"
            "if mode == 'exceed':\n"
            "    # Write live token usage totaling ~$0.15 at SubQ list rates (100K uncached=$0.01 + 4M cached=$0.04 + 200K out=$0.10)\n"
            "    tot = {'input_tokens': 4100000, 'cached_input_tokens': 4000000, 'output_tokens': 200000, 'reasoning_output_tokens': 100000}\n"
            "    with log_file.open('a', encoding='utf-8') as lf:\n"
            "        lf.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': tot, 'last_token_usage': {'input_tokens': 250000}}}}) + '\\n')\n"
            "    time.sleep(30)\n"
            "elif mode == 'wait_signal':\n"
            "    tot = {'input_tokens': 1100000, 'cached_input_tokens': 1000000, 'output_tokens': 100000, 'reasoning_output_tokens': 40000}\n"
            "    with log_file.open('a', encoding='utf-8') as lf:\n"
            "        lf.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': tot, 'last_token_usage': {'input_tokens': 180000}}}}) + '\\n')\n"
            "    ready = Path(os.environ['STUB_READY_FILE'])\n"
            "    ready.write_text('ready', encoding='utf-8')\n"
            "    time.sleep(30)\n",
            encoding="utf-8",
        )
        cap_codex.chmod(0o755)
        os.environ["SUBQ_ORCH_CODEX_BIN"] = str(cap_codex)
        os.environ["SUBQ_ORCH_NO_PTY"] = "1"
        os.environ["SUBQ_ORCH_CODEX_SESSIONS_DIR"] = str(sessions_dir)
        os.environ["SUBQ_ORCH_CAP_POLL_S"] = "0.05"
        try:
            # 1. Live `--max-usd 0.10` stops runaway run well before 30s sleep and logs stopped spend to ledger
            t0 = time.monotonic()
            out_cap = self.root / "cap_out.md"
            rc = se.main([
                "codex", "reviewer", "Run long research.",
                "--via", "subq",
                "--max-usd", "0.10",
                "--out", str(out_cap),
                "--quiet",
            ])
            elapsed = time.monotonic() - t0
            self.assertEqual(rc, se.EXIT_GATE)
            self.assertLess(elapsed, 8.0)
            ledger = se.read_ledger()
            self.assertEqual(ledger[-1]["kind"], "codex")
            self.assertEqual(ledger[-1]["stopped_reason"], "cap")
            self.assertAlmostEqual(ledger[-1]["cost"], 0.15, places=4)
            self.assertEqual(ledger[-1]["request_id"], "thr_cap_001")
            self.assertEqual(ledger[-1]["peak_context_tokens"], 250000)
            today_str = dt.datetime.now().strftime("%Y-%m-%d")
            self.assertGreaterEqual(se.spent(ledger, today_str), 0.15)

            # 2. `--resume thr_cap_001 --max-usd 0.05` meters and logs ONLY incremental delta (~$0.01065), NOT cumulative $0.16!
            out_res = self.root / "resumed_out.md"
            rc_res = se.main([
                "codex", "reviewer", "Finish writing up.",
                "--via", "subq",
                "--resume", "thr_cap_001",
                "--max-usd", "0.05",
                "--out", str(out_res),
                "--quiet",
            ])
            self.assertEqual(rc_res, se.EXIT_OK)
            calls = [json.loads(ln) for ln in record_file.read_text(encoding="utf-8").splitlines()]
            resume_argv = calls[-1]
            self.assertIn("resume", resume_argv)
            self.assertEqual(resume_argv[-2:], ["thr_cap_001", "Finish writing up."])
            ledger_after = se.read_ledger()
            self.assertEqual(ledger_after[-1]["resumed_from"], "thr_cap_001")
            # Exact delta: 5K uncached ($0.0005) + 15K cached ($0.00015) + 20K out ($0.01) = $0.01065
            self.assertAlmostEqual(ledger_after[-1]["cost"], 0.01065, places=5)
            self.assertEqual(ledger_after[-1]["prompt_tokens"], 20000)
            self.assertEqual(ledger_after[-1]["cached_tokens"], 15000)
            self.assertEqual(ledger_after[-1]["completion_tokens"], 20000)
            self.assertIn("citations=1/1", out_res.read_text(encoding="utf-8"))

            # Short / path-traversal session IDs rejected; missing log on --resume with --max-usd rejected
            self.assertEqual(se.main(["codex", "reviewer", "Bad sid.", "--resume", "../etc", "--estimate"]), se.EXIT_USAGE)
            self.assertEqual(se.main(["codex", "reviewer", "Short sid.", "--resume", "1", "--estimate"]), se.EXIT_USAGE)
            self.assertEqual(
                se.main(["codex", "reviewer", "Missing log.", "--via", "subq", "--resume", "thr_missing_999", "--max-usd", "0.20", "--quiet"]),
                se.EXIT_USAGE,
            )

            # 3. External SIGTERM sent to `savant_exec.py codex` still logs partial spend to ledger.jsonl and prints Resume hint
            import signal as sig_mod
            import subprocess as sp_mod
            ready_file = self.root / "sig_ready"
            env_sub = dict(os.environ)
            env_sub["STUB_CAP_MODE"] = "wait_signal"
            env_sub["STUB_TID"] = "thr_sig_002"
            env_sub["STUB_READY_FILE"] = str(ready_file)
            proc = sp_mod.Popen(
                [
                    sys.executable,
                    str(Path(se.__file__).resolve()),
                    "codex", "reviewer", "Long task to interrupt.",
                    "--via", "subq",
                    "--max-usd", "0.45",
                    "--out", str(self.root / "sig_out.md"),
                    "--quiet",
                ],
                env=env_sub,
                cwd=str(self.work),
                stdout=sp_mod.PIPE,
                stderr=sp_mod.PIPE,
                text=True,
            )
            try:
                deadline = time.monotonic() + 8.0
                while not ready_file.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(ready_file.exists(), "stub codex did not reach wait_signal ready state")
                proc.send_signal(sig_mod.SIGTERM)
                _so, err_txt = proc.communicate(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 128 + sig_mod.SIGTERM)
            self.assertIn("THREAD_ID=thr_sig_002", err_txt)
            self.assertIn("Resume with:", err_txt)
            ledger_sig = se.read_ledger()
            self.assertEqual(ledger_sig[-1]["stopped_reason"], "signal")
            self.assertEqual(ledger_sig[-1]["request_id"], "thr_sig_002")
            # 100K uncached ($0.01) + 1M cached ($0.01) + 100K out ($0.05) = $0.07
            self.assertAlmostEqual(ledger_sig[-1]["cost"], 0.07, places=4)
        finally:
            os.environ.pop("SUBQ_ORCH_CODEX_SESSIONS_DIR", None)
            os.environ.pop("SUBQ_ORCH_CAP_POLL_S", None)

    def test_codex_triangular_estimate_two_stage_schema_zero_commands_and_tool_limit(self):
        # 1. Triangular growth model produces realistic 160-call cost (~$0.40-$0.55) instead of $0.03
        est_160 = cr.estimate_codex_cost(
            first_turn_in=14_000,
            est_calls=160,
            growth_per_call=1_800,
            out_per_call=1_800,
            price_in=0.10 / 1e6,
            price_cached=0.01 / 1e6,
            price_out=0.50 / 1e6,
        )
        self.assertGreater(est_160["peak_context_tokens"], 250_000)
        self.assertGreater(est_160["estimated_usd"], 0.35)
        self.assertLess(est_160["estimated_usd"], 0.65)
        # 160-call estimate on SubQ exceeds default $0.50 gate without --approved-usd
        est_high = cr.estimate_codex_cost(
            first_turn_in=16_000,
            est_calls=180,
            growth_per_call=2_200,
            price_in=0.10 / 1e6,
            price_cached=0.01 / 1e6,
            price_out=0.50 / 1e6,
        )
        self.assertGreater(est_high["estimated_usd"], 0.50)

        # 2. Fake codex testing 0-command rejection, two-stage --schema, and --max-tool-tokens
        record_file = self.root / "stage_call.json"
        stub = self.root / "stage_codex.py"
        stub.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('codex-cli 0.180.0-stage'); sys.exit(0)\n"
            "if args == ['debug', 'models', '--bundled']:\n"
            "    print(json.dumps({'models': [{'slug': 'gpt-6.3-astra'}]})); sys.exit(0)\n"
            f"Path({str(record_file)!r}).write_text(json.dumps(args), encoding='utf-8')\n"
            "out_path = None\n"
            "for i, a in enumerate(args):\n"
            "    if a == '-o' and i + 1 < len(args):\n"
            "        out_path = Path(args[i + 1])\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 'thr_stage_01'}))\n"
            "mode = os.environ.get('STUB_STAGE_MODE', 'with_cmd')\n"
            "if mode == 'with_cmd':\n"
            "    print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'python3 lookup.py'}}))\n"
            "    ans = 'Verified evidence for alpha: attested form alpha-1.'\n"
            "elif mode == 'leak_secret':\n"
            "    print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'cat secret'}}))\n"
            "    ans = 'Found key sk-ant-secret12345678901234567890 in repo.'\n"
            "else:\n"
            "    ans = '{\"entries\": []}'\n"
            "if out_path: out_path.write_text(ans, encoding='utf-8')\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': ans}}))\n"
            "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 16000, 'cached_input_tokens': 0, 'output_tokens': 80, 'reasoning_output_tokens': 20}}))\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        os.environ["SUBQ_ORCH_CODEX_BIN"] = str(stub)
        os.environ["SUBQ_ORCH_NO_PTY"] = "1"

        # 2a. Zero-command run on `reviewer` fails with EXIT_EMPTY and logs failure
        os.environ["STUB_STAGE_MODE"] = "zero_cmd"
        try:
            rc_zero = se.main(["codex", "reviewer", "Research packet.", "--quiet"])
        finally:
            os.environ.pop("STUB_STAGE_MODE", None)
        self.assertEqual(rc_zero, se.EXIT_EMPTY)
        self.assertIn("insufficient tool use", se.read_failures()[-1]["status"])

        # Explicit --min-commands 0 on `reviewer` and default `chat` profile both permit 0 commands
        os.environ["STUB_STAGE_MODE"] = "zero_cmd"
        try:
            self.assertEqual(se.main(["codex", "reviewer", "Zero allowed.", "--min-commands", "0", "--quiet"]), se.EXIT_OK)
            self.assertEqual(se.main(["codex", "chat", "Quick question.", "--quiet"]), se.EXIT_OK)
        finally:
            os.environ.pop("STUB_STAGE_MODE", None)

        # --cd pointing to a forbidden protected dir (.git) is blocked by egress guard
        git_dir = self.work / ".git"
        git_dir.mkdir(exist_ok=True)
        self.assertEqual(se.main(["codex", "reviewer", "Check.", "--cd", str(git_dir), "--estimate"]), se.EXIT_EGRESS)

        # 2b. Two-stage `--schema`: Codex receives NO `--output-schema`, Stage 1 report saved, Stage 2 emits strict JSON
        schema_file = self.root / "review_schema.json"
        schema_file.write_text(
            json.dumps({
                "type": "object",
                "properties": {"entries": {"type": "array"}},
                "required": ["entries"],
                "additionalProperties": False,
            }),
            encoding="utf-8",
        )
        self.state.reply_text = json.dumps({"entries": [{"name": "alpha", "grade": "strong"}]})
        self.state.requests.clear()
        out_json = self.root / "two_stage.json"
        rc_s2 = se.main([
            "codex", "reviewer", "Review alpha.",
            "--schema", str(schema_file),
            "--max-tool-tokens", "1200",
            "--out", str(out_json),
            "--quiet",
        ])
        self.assertEqual(rc_s2, se.EXIT_OK)
        codex_argv = json.loads(record_file.read_text(encoding="utf-8"))
        self.assertNotIn("--output-schema", codex_argv)
        self.assertIn("tool_output_token_limit=1200", codex_argv)
        dev_arg = next(a for a in codex_argv if a.startswith("developer_instructions="))
        self.assertIn("yield_time_ms", dev_arg)
        self.assertIn("Batch related lookups", dev_arg)
        self.assertTrue(out_json.with_suffix(".stage1.md").exists())
        self.assertEqual(json.loads(out_json.read_text(encoding="utf-8")), {"entries": [{"name": "alpha", "grade": "strong"}]})
        # Stage 2 hit /v1/chat/completions with strict json_schema carrying Stage 1 report and logged `codex-format`
        s2_req = next(b for p, b in self.state.requests if p == "/v1/chat/completions")
        self.assertEqual(s2_req["response_format"]["type"], "json_schema")
        self.assertIn("attested form alpha-1", s2_req["messages"][1]["content"])
        self.assertEqual(se.read_ledger()[-1]["profile"], "codex-format")

        # 2c. Stage 2 egress guard blocks a secret discovered in Stage 1 report without sending it to Stage 2 API
        self.state.requests.clear()
        os.environ["STUB_STAGE_MODE"] = "leak_secret"
        out_leak = self.root / "leak_stage2.json"
        try:
            rc_leak = se.main(["codex", "reviewer", "Leak test.", "--schema", str(schema_file), "--out", str(out_leak), "--quiet"])
        finally:
            os.environ.pop("STUB_STAGE_MODE", None)
        self.assertEqual(rc_leak, se.EXIT_EGRESS)
        self.assertEqual([p for p, _ in self.state.requests if p == "/v1/chat/completions"], [])
        self.assertFalse(out_leak.exists())  # must not write raw Markdown into .json on Stage 2 failure

        # --max-tool-tokens 0 omits tool_output_token_limit override
        self.assertEqual(se.main(["codex", "reviewer", "No limit.", "--max-tool-tokens", "0", "--quiet"]), se.EXIT_OK)
        argv_nolim = json.loads(record_file.read_text(encoding="utf-8"))
        self.assertFalse(any(a.startswith("tool_output_token_limit=") for a in argv_nolim))

    def test_codex_batch_parallel_shared_budget_resume_and_coverage(self):
        packets_dir = self.root / "packets"
        packets_dir.mkdir()
        (packets_dir / "pkt1.json").write_text(json.dumps({"packet": "pkt1", "names": ["alpha", "beta"]}), encoding="utf-8")
        (packets_dir / "pkt2.json").write_text(json.dumps({"packet": "pkt2", "names": ["gamma", "delta"]}), encoding="utf-8")
        (packets_dir / "pkt3.json").write_text(json.dumps({"packet": "pkt3", "names": ["epsilon"]}), encoding="utf-8")
        brief_file = self.root / "BRIEF.md"
        brief_file.write_text("Review every name in your packet carefully.\n", encoding="utf-8")
        schema_file = self.root / "batch_schema.json"
        schema_file.write_text(
            json.dumps({
                "type": "object",
                "properties": {"entries": {"type": "array"}},
                "required": ["entries"],
                "additionalProperties": False,
            }),
            encoding="utf-8",
        )

        sessions_dir = self.root / "batch_sessions"
        sessions_dir.mkdir()
        call_counter = self.root / "batch_calls.log"
        batch_codex = self.root / "batch_codex.py"
        batch_codex.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, re, sys, time\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('codex-cli 0.180.0-batch'); sys.exit(0)\n"
            "if args == ['debug', 'models', '--bundled']:\n"
            "    print(json.dumps({'models': [{'slug': 'gpt-6.3-astra'}]})); sys.exit(0)\n"
            "prompt = args[-1]\n"
            "m = re.search(r'<packet id=\"([^\"]+)\"', prompt) or re.search(r'packet `([^`]+)`', prompt)\n"
            "pid = m.group(1) if m else 'unknown'\n"
            "is_resume = 'resume' in args\n"
            f"with open({str(call_counter)!r}, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(('resume:' if is_resume else 'fresh:') + pid + '\\n')\n"
            "out_path = None\n"
            "for i, a in enumerate(args):\n"
            "    if a == '-o' and i + 1 < len(args):\n"
            "        out_path = Path(args[i + 1])\n"
            "tid = f'thr_batch_{pid}'\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': tid}), flush=True)\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution', 'command': f'lookup {pid}'}}), flush=True)\n"
            "mode = os.environ.get('STUB_BATCH_MODE', 'ok')\n"
            "if mode == 'exceed_shared':\n"
            "    sess_root = Path(os.environ['SUBQ_ORCH_CODEX_SESSIONS_DIR']) / '2026' / '12' / '25'\n"
            "    sess_root.mkdir(parents=True, exist_ok=True)\n"
            "    log_file = sess_root / f'rollout-{tid}.jsonl'\n"
            "    # Each worker burns ~$0.11 at SubQ list rates (100K uncached=$0.01 + 200K out=$0.10)\n"
            "    tot = {'input_tokens': 100000, 'cached_input_tokens': 0, 'output_tokens': 200000, 'reasoning_output_tokens': 50000}\n"
            "    log_file.write_text(json.dumps({'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': tot, 'last_token_usage': {'input_tokens': 100000}}}}) + '\\n', encoding='utf-8')\n"
            "    time.sleep(30)\n"
            "mapping = {\n"
            "    'pkt1': ['alpha', 'beta'],\n"
            "    'pkt2': ['gamma'] if mode == 'bad_cov' else ['gamma', 'delta'],\n"
            "    'pkt3': ['epsilon'],\n"
            "}\n"
            "if mode == 'markdown':\n"
            "    txt = f'## Report for {pid}\\nAll reviewed cleanly.'\n"
            "else:\n"
            "    payload = {'packet': pid, 'entries': [{'name': n, 'grade': 'plausible'} for n in mapping.get(pid, [])]}\n"
            "    txt = json.dumps(payload)\n"
            "if out_path: out_path.write_text(txt, encoding='utf-8')\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': txt}}), flush=True)\n"
            "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 16000, 'cached_input_tokens': 8000, 'output_tokens': 100, 'reasoning_output_tokens': 20}}), flush=True)\n",
            encoding="utf-8",
        )
        batch_codex.chmod(0o755)
        os.environ["SUBQ_ORCH_CODEX_BIN"] = str(batch_codex)
        os.environ["SUBQ_ORCH_NO_PTY"] = "1"
        os.environ["SUBQ_ORCH_CODEX_SESSIONS_DIR"] = str(sessions_dir)
        os.environ["SUBQ_ORCH_CAP_POLL_S"] = "0.05"
        os.environ["SUBQ_ORCH_BATCH_PROGRESS_S"] = "0.2"
        try:
            # 1. Estimate quote passes without launching workers
            self.assertEqual(
                se.main([
                    "codex-batch", "reviewer", str(packets_dir),
                    "--brief-file", str(brief_file),
                    "--parallel", "2",
                    "--total-usd", "2.00",
                    "--estimate",
                ]),
                se.EXIT_OK,
            )
            self.assertFalse(call_counter.exists())

            # 2. Full batch run with coverage check (raw JSON from stub, no Stage 2 needed) + idempotent --resume
            out_ok = self.root / "batch_ok"
            rc_ok = se.main([
                "codex-batch", "reviewer", str(packets_dir),
                "--brief-file", str(brief_file),
                "--parallel", "2",
                "--total-usd", "2.00",
                "--approved-usd", "2.00",
                "--out-dir", str(out_ok),
                "--quiet",
            ])
            self.assertEqual(rc_ok, se.EXIT_OK)
            state_ok = json.loads((out_ok / "batch-state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state_ok["packets"]), 3)
            for pid in ("pkt1", "pkt2", "pkt3"):
                self.assertEqual(state_ok["packets"][pid]["status"], "ok")
                self.assertTrue(state_ok["packets"][pid]["coverage_ok"])
            calls_before_resume = len(call_counter.read_text(encoding="utf-8").splitlines())
            self.assertEqual(calls_before_resume, 3)

            # Re-running with --resume skips all 3 completed packets
            rc_skip = se.main([
                "codex-batch", "reviewer", str(packets_dir),
                "--brief-file", str(brief_file),
                "--parallel", "2",
                "--total-usd", "2.00",
                "--approved-usd", "2.00",
                "--out-dir", str(out_ok),
                "--resume",
                "--quiet",
            ])
            self.assertEqual(rc_skip, se.EXIT_OK)
            self.assertEqual(len(call_counter.read_text(encoding="utf-8").splitlines()), calls_before_resume)

            # 3. Missing item in pkt2 triggers coverage_failed and non-zero exit
            os.environ["STUB_BATCH_MODE"] = "bad_cov"
            out_cov = self.root / "batch_cov"
            try:
                rc_cov = se.main([
                    "codex-batch", "reviewer", str(packets_dir),
                    "--brief-file", str(brief_file),
                    "--parallel", "2",
                    "--total-usd", "2.00",
                    "--approved-usd", "2.00",
                    "--out-dir", str(out_cov),
                    "--quiet",
                ])
            finally:
                os.environ.pop("STUB_BATCH_MODE", None)
            self.assertEqual(rc_cov, se.EXIT_API)
            st_cov = json.loads((out_cov / "batch-state.json").read_text(encoding="utf-8"))
            self.assertFalse(st_cov["packets"]["pkt2"]["coverage_ok"])
            self.assertEqual(st_cov["packets"]["pkt2"]["coverage"]["missing"], ["delta"])

            # 4. Shared --total-usd 0.15 stops parallel workers live, records partial spend, and `--resume` finishes them!
            os.environ["STUB_BATCH_MODE"] = "exceed_shared"
            out_cap = self.root / "batch_cap"
            ledger_before = len(se.read_ledger())
            t0 = time.monotonic()
            try:
                rc_cap = se.main([
                    "codex-batch", "reviewer", str(packets_dir),
                    "--via", "subq",
                    "--brief-file", str(brief_file),
                    "--parallel", "2",
                    "--total-usd", "0.15",
                    "--approved-usd", "0.15",
                    "--out-dir", str(out_cap),
                    "--quiet",
                ])
            finally:
                os.environ.pop("STUB_BATCH_MODE", None)
            self.assertLess(time.monotonic() - t0, 8.0)
            self.assertEqual(rc_cap, se.EXIT_GATE)
            st_cap = json.loads((out_cap / "batch-state.json").read_text(encoding="utf-8"))
            self.assertEqual(st_cap["meta"]["stop_reason"], "total_cap")
            stopped_pkts = [k for k, v in st_cap["packets"].items() if v.get("status") == "stopped_at_cap"]
            self.assertGreaterEqual(len(stopped_pkts), 1)
            for spid in stopped_pkts:
                self.assertTrue(st_cap["packets"][spid]["thread_id"])
            new_ledger = se.read_ledger()[ledger_before:]
            self.assertGreaterEqual(len(new_ledger), 1)
            self.assertGreater(sum(e["cost"] for e in new_ledger), 0.10)

            # Resuming `out_cap` resumes stopped threads via `codex exec ... resume` and finishes all 3 packets!
            calls_before_cap_resume = len(call_counter.read_text(encoding="utf-8").splitlines())
            rc_cap_res = se.main([
                "codex-batch", "reviewer", str(packets_dir),
                "--via", "subq",
                "--brief-file", str(brief_file),
                "--parallel", "2",
                "--total-usd", "1.00",
                "--approved-usd", "1.00",
                "--out-dir", str(out_cap),
                "--resume",
                "--quiet",
            ])
            self.assertEqual(rc_cap_res, se.EXIT_OK)
            resumed_log = call_counter.read_text(encoding="utf-8").splitlines()[calls_before_cap_resume:]
            self.assertTrue(any(ln.startswith("resume:") for ln in resumed_log))
            st_cap_done = json.loads((out_cap / "batch-state.json").read_text(encoding="utf-8"))
            for pid in ("pkt1", "pkt2", "pkt3"):
                self.assertEqual(st_cap_done["packets"][pid]["status"], "ok")
                self.assertTrue(st_cap_done["packets"][pid]["coverage_ok"])

            # 5. Two-stage `--schema` in `codex-batch` (using `schema_file`) + Markdown non-JSON packet safety + edge-case guards
            out_s2 = self.root / "batch_s2"
            self.state.reply_text = json.dumps({"entries": [{"name": "epsilon", "grade": "strong"}]})
            self.state.requests.clear()
            rc_bs2 = se.main([
                "codex-batch", "reviewer", str(packets_dir / "pkt3.json"),
                "--brief-file", str(brief_file),
                "--schema", str(schema_file),
                "--total-usd", "0.40",
                "--out-dir", str(out_s2),
                "--quiet",
            ])
            self.assertEqual(rc_bs2, se.EXIT_OK)
            self.assertTrue((out_s2 / "pkt3.stage1.md").exists())
            self.assertTrue((out_s2 / "pkt3.json").exists())
            self.assertGreaterEqual(len([p for p, _ in self.state.requests if p == "/v1/chat/completions"]), 1)

            # Plain Markdown output without --schema on JSON packets does NOT falsely fail JSON coverage
            os.environ["STUB_BATCH_MODE"] = "markdown"
            out_md = self.root / "batch_md"
            try:
                rc_md = se.main([
                    "codex-batch", "reviewer", str(packets_dir / "pkt3.json"),
                    "--brief-file", str(brief_file),
                    "--total-usd", "0.40",
                    "--out-dir", str(out_md),
                    "--quiet",
                ])
            finally:
                os.environ.pop("STUB_BATCH_MODE", None)
            self.assertEqual(rc_md, se.EXIT_OK)

            # Guards: --resume without --out-dir rejected; --out-dir == packets_dir with --schema (same .json) rejected
            self.assertEqual(
                se.main(["codex-batch", "reviewer", str(packets_dir), "--resume", "--estimate"]),
                se.EXIT_USAGE,
            )
            self.assertEqual(
                se.main(["codex-batch", "reviewer", str(packets_dir), "--schema", str(schema_file), "--out-dir", str(packets_dir), "--estimate"]),
                se.EXIT_USAGE,
            )

            # Direct unit checks for check_packet_coverage duplicates & unidentified rows
            import codex_batch as cb_mod
            ok_dup, info_dup = cb_mod.check_packet_coverage(
                json.dumps({"entries": [{"name": "a"}, {"name": "a"}]}),
                ["a"],
            )
            self.assertFalse(ok_dup)
            self.assertEqual(info_dup["duplicates"], ["a"])
            ok_unid, info_unid = cb_mod.check_packet_coverage(
                json.dumps({"entries": [{"name": "a"}, {"oops": 1}]}),
                ["a"],
            )
            self.assertFalse(ok_unid)
            self.assertEqual(info_unid["unidentified"], 1)
        finally:
            os.environ.pop("SUBQ_ORCH_CODEX_SESSIONS_DIR", None)
            os.environ.pop("SUBQ_ORCH_CAP_POLL_S", None)
            os.environ.pop("SUBQ_ORCH_BATCH_PROGRESS_S", None)


if __name__ == "__main__":
    unittest.main()
