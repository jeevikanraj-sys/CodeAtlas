"""Parser checks. Run from the repository root:

    python -m unittest discover -s tests -v
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.parser import parse_file, parse_text, parser_for_path  # noqa: E402
from app.parser.__main__ import main as cli_main  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "cobol")


def A(text):  # area A, fixed format
    return " " * 7 + text


def B(text):  # area B, fixed format
    return " " * 11 + text


def fixed(*lines):
    return "\n".join(lines) + "\n"


def by_name(items, name):
    found = [i for i in items if i["name"] == name]
    assert found, f"{name} not found"
    return found[0]


class SampleProgramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = parse_file(os.path.join(FIXTURES, "acctstat.cob"), base_dir=ROOT)

    def test_status_and_identity(self):
        self.assertEqual(self.r["status"], "ok")
        self.assertEqual(self.r["program_id"], "ACCTSTAT")
        self.assertEqual(self.r["source_format"], "fixed")
        self.assertEqual(self.r["file"], "tests/fixtures/cobol/acctstat.cob")
        self.assertEqual(len(self.r["source_hash"]), 64)

    def test_division_spans(self):
        spans = {d["name"]: (d["start_line"], d["end_line"]) for d in self.r["divisions"]}
        self.assertEqual(spans, {
            "IDENTIFICATION": (5, 7), "ENVIRONMENT": (8, 13),
            "DATA": (14, 26), "PROCEDURE": (27, 54),
        })

    def test_sections_and_paragraphs(self):
        self.assertEqual([s["name"] for s in self.r["sections"]],
                         ["INPUT-OUTPUT", "FILE", "WORKING-STORAGE"])
        proc = [(p["name"], p["start_line"], p["end_line"]) for p in self.r["paragraphs"]
                if p["division"] == "PROCEDURE"]
        self.assertEqual(proc, [
            ("0000-MAIN", 28, 32), ("1000-INITIALIZE", 33, 35),
            ("2000-PROCESS-ACCOUNT", 36, 46), ("8000-READ-ACCOUNT", 47, 50),
            ("9000-FINALIZE", 51, 54),
        ])

    def test_copybook_resolved_with_hash(self):
        (copy,) = self.r["copy_statements"]
        self.assertEqual(copy["name"], "ACCTREC")
        self.assertEqual(copy["status"], "resolved")
        self.assertEqual(copy["start_line"], 17)
        self.assertEqual(copy["resolved_path"], "tests/fixtures/cobol/ACCTREC.cpy")
        self.assertEqual(self.r["copybooks"][0]["source_hash"], copy["source_hash"])

    def test_copybook_items_keep_their_own_location(self):
        status = by_name(self.r["data_items"], "ACCT-STATUS")
        self.assertEqual(status["file"], "tests/fixtures/cobol/ACCTREC.cpy")
        self.assertEqual(status["start_line"], 7)
        self.assertEqual(status["extent_end_line"], 10)
        self.assertEqual(status["path"], ["ACCOUNT-RECORD", "ACCT-STATUS"])
        self.assertEqual(status["fd"], "ACCOUNT-FILE")
        self.assertEqual(status["section"], "FILE SECTION")
        inactive = by_name(self.r["data_items"], "ACCT-INACTIVE")
        self.assertEqual(inactive["level"], 88)
        self.assertEqual(inactive["values"], ["'I'"])
        self.assertEqual(inactive["parent"], status["id"])

    def test_data_clauses(self):
        count = by_name(self.r["data_items"], "WS-READ-COUNT")
        self.assertEqual((count["picture"], count["usage"], count["value"]), ("9(5)", "COMP-3", "ZERO"))
        self.assertEqual(count["path"], ["WS-COUNTERS", "WS-READ-COUNT"])
        limit = by_name(self.r["data_items"], "WS-INACTIVE-LIMIT")
        self.assertEqual((limit["picture"], limit["usage"], limit["value"]), ("S9(4)", "COMP", "365"))
        balance = by_name(self.r["data_items"], "ACCT-BALANCE")
        self.assertEqual(balance["picture"], "S9(9)V99")
        self.assertTrue(all(not i["unparsed"] for i in self.r["data_items"]))

    def test_where_is_account_status_set(self):
        modified = self.r["xref"]["ACCT-STATUS"]["modified"]
        self.assertEqual([(m["line"], m["via"]) for m in modified],
                         [(40, "ACCT-INACTIVE"), (43, "ACCT-ACTIVE")])
        self.assertEqual(modified[0]["paragraph"], "2000-PROCESS-ACCOUNT")

    def test_statement_reads_writes_targets(self):
        stmts = {s["start_line"]: s for s in self.r["statements"]}
        self.assertEqual(stmts[45]["writes"], ["WS-LAST-STATUS"])
        self.assertEqual(stmts[45]["reads"], ["ACCT-STATUS"])
        self.assertEqual(stmts[37]["writes"], ["WS-READ-COUNT"])
        self.assertEqual(stmts[30]["targets"], ["2000-PROCESS-ACCOUNT"])
        self.assertEqual(stmts[30]["reads"], ["WS-END-OF-FILE"])
        self.assertEqual(stmts[48]["files"], ["ACCOUNT-FILE"])

    def test_file_control(self):
        (sel,) = self.r["file_control"]
        self.assertEqual(sel["assign"], "ACCOUNTS.DAT")
        self.assertEqual(sel["organization"], "LINE SEQUENTIAL")
        self.assertEqual(sel["file_status"], "WS-FILE-STATUS")

    def test_result_is_json_and_deterministic(self):
        again = parse_file(os.path.join(FIXTURES, "acctstat.cob"), base_dir=ROOT)
        self.assertEqual(json.dumps(self.r, sort_keys=True), json.dumps(again, sort_keys=True))


class UnresolvedCopybookTest(unittest.TestCase):
    def test_missing_copybook_is_explicit(self):
        r = parse_file(os.path.join(FIXTURES, "acctmiss.cob"), base_dir=ROOT)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["copy_statements"][0]["status"], "unresolved")
        kinds = {(u["kind"], u["name"]) for u in r["unresolved"]}
        self.assertIn(("copybook", "ACCTMISS"), kinds)
        self.assertIn(("data-name", "ACCT-STATUS"), kinds)
        status = next(u for u in r["unresolved"] if u["name"] == "ACCT-STATUS")
        self.assertIn("ACCTMISS", status["reason"])
        self.assertEqual(status["locations"], [{"file": "tests/fixtures/cobol/acctmiss.cob", "line": 45}])

    def test_unknown_perform_target(self):
        r = parse_text(fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. T."),
            A("PROCEDURE DIVISION."), A("MAIN-PARA."), B("PERFORM NO-SUCH-PARA"), B("GOBACK."),
        ))
        self.assertIn(("procedure", "NO-SUCH-PARA"), {(u["kind"], u["name"]) for u in r["unresolved"]})


class CopyExpansionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.lib = os.path.join(self.dir, "copylib")
        os.mkdir(self.lib)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.dir, rel)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def program(self, *copy_lines):
        return self.write("prog.cbl", fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. PROG."),
            A("DATA DIVISION."), A("WORKING-STORAGE SECTION."),
            *[B(line) for line in copy_lines],
            A("PROCEDURE DIVISION."), A("MAIN-PARA."), B("GOBACK."),
        ))

    def test_search_dir_and_case_insensitive_name(self):
        self.write("copylib/custrec.CPY", fixed(A("01  CUST-REC."), B("05  CUST-ID  PIC 9(6).")))
        r = parse_file(self.program("COPY CUSTREC."), copybook_dirs=[self.lib], base_dir=self.dir)
        self.assertEqual(r["copy_statements"][0]["resolved_path"], "copylib/custrec.CPY")
        self.assertEqual(by_name(r["data_items"], "CUST-ID")["start_line"], 2)

    def test_replacing_pseudo_text_and_tag(self):
        self.write("copylib/TAGREC.cpy", fixed(
            A("01  :PFX:-REC."), B("05  :PFX:-ID     PIC 9(6)."), B("05  OLD-NAME     PIC X(5) VALUE 'OLD-NAME'.")))
        r = parse_file(self.program("COPY TAGREC REPLACING ==:PFX:== BY ==WS-CUST==",
                                    "             OLD-NAME BY NEW-NAME."),
                       copybook_dirs=[self.lib], base_dir=self.dir)
        names = [i["name"] for i in r["data_items"]]
        self.assertEqual(names, ["WS-CUST-REC", "WS-CUST-ID", "NEW-NAME"])
        self.assertEqual(by_name(r["data_items"], "NEW-NAME")["value"], "'OLD-NAME'")  # literal untouched
        self.assertEqual(r["copy_statements"][0]["replacing"][0], {"mode": "exact", "from": ":PFX:", "to": "WS-CUST"})

    def test_replacing_leading(self):
        self.write("copylib/LEAD.cpy", fixed(A("01  XX-REC."), B("05  XX-ID PIC 9.")))
        r = parse_file(self.program("COPY LEAD REPLACING LEADING ==XX== BY ==YY==."),
                       copybook_dirs=[self.lib], base_dir=self.dir)
        self.assertEqual([i["name"] for i in r["data_items"]], ["YY-REC", "YY-ID"])

    def test_nested_copy_and_cycle(self):
        self.write("copylib/OUTER.cpy", fixed(A("01  OUTER-REC."), B("COPY INNER.")))
        self.write("copylib/INNER.cpy", fixed(B("05  INNER-ID PIC 9."), B("COPY OUTER.")))
        r = parse_file(self.program("COPY OUTER."), copybook_dirs=[self.lib], base_dir=self.dir)
        statuses = [(c["name"], c["status"], c["depth"]) for c in r["copy_statements"]]
        self.assertEqual(statuses, [("OUTER", "resolved", 0), ("INNER", "resolved", 1), ("OUTER", "cycle", 2)])
        self.assertEqual(by_name(r["data_items"], "INNER-ID")["path"], ["OUTER-REC", "INNER-ID"])
        self.assertEqual(r["status"], "partial")

    def test_copy_cut_at_column_72_does_not_swallow_next_division(self):
        self.write("copylib/TAGREC.cpy", fixed(A("01  :PFX:-REC.")))
        r = parse_file(self.program("COPY TAGREC REPLACING ==:PFX:== BY ==WS-CUST== OLD-NAME BY NEW-NAME."),
                       copybook_dirs=[self.lib], base_dir=self.dir)
        self.assertIn("copy-missing-period", [w["code"] for w in r["warnings"]])
        self.assertEqual([d["name"] for d in r["divisions"]], ["IDENTIFICATION", "DATA", "PROCEDURE"])

    def test_copybook_does_not_resolve_to_program_itself(self):
        path = self.program("COPY PROG.")
        r = parse_file(path, base_dir=self.dir)
        self.assertEqual(r["copy_statements"][0]["status"], "unresolved")

    def test_copybook_parsed_on_its_own(self):
        r = parse_file(os.path.join(FIXTURES, "ACCTREC.cpy"), base_dir=ROOT)
        self.assertEqual(r["kind"], "copybook")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(r["data_items"]), 10)


class FormatTest(unittest.TestCase):
    def test_sequence_numbers_comments_and_identification_area(self):
        src = (
            "000100 IDENTIFICATION DIVISION.                                         ACCT0001\n"
            "000200 PROGRAM-ID. SEQTEST.                                             ACCT0002\n"
            "000300* MOVE IGNORED TO NOTHING.\n"
            "000400 DATA DIVISION.\n"
            "000500 WORKING-STORAGE SECTION.\n"
            "000600 01  WS-A  PIC X(3).                                              ACCT0006\n"
            "000700 PROCEDURE DIVISION.\n"
            "000800 MAIN-PARA.\n"
            "000900     MOVE 'ABC' TO WS-A                                           ACCT0009\n"
            "001000     GOBACK.\n"
        )
        r = parse_text(src)
        self.assertEqual(r["status"], "ok", r["unresolved"] + r["unsupported"])
        self.assertEqual(r["program_id"], "SEQTEST")
        (move, _) = r["statements"]
        self.assertEqual((move["start_line"], move["writes"]), (9, ["WS-A"]))

    def test_continued_literal(self):
        first = B("01  WS-MSG PIC X(80) VALUE 'HELLO")
        pad = 72 - len(first)  # the literal runs to column 72
        first += " " * pad
        src = fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. CONT."),
            A("DATA DIVISION."), A("WORKING-STORAGE SECTION."),
            first,
            "      -    'WORLD'.",
        )
        r = parse_text(src)
        msg = by_name(r["data_items"], "WS-MSG")
        self.assertEqual(msg["value"], "'HELLO" + " " * pad + "WORLD'")
        self.assertEqual((msg["start_line"], msg["end_line"]), (5, 6))

    def test_free_format(self):
        src = (
            ">>SOURCE FORMAT FREE\n"
            "IDENTIFICATION DIVISION.\n"
            "PROGRAM-ID. FREEPROG.\n"
            "DATA DIVISION.\n"
            "WORKING-STORAGE SECTION.\n"
            "01 WS-TOTAL PIC 9(5)V99 VALUE 0. *> running total\n"
            "PROCEDURE DIVISION.\n"
            "MAIN-PARA.\n"
            "    COMPUTE WS-TOTAL = WS-TOTAL + 1.50\n"
            "    GOBACK.\n"
        )
        r = parse_text(src)
        self.assertEqual(r["source_format"], "free")
        self.assertEqual(r["status"], "ok", r["unresolved"])
        self.assertEqual([p["name"] for p in r["paragraphs"] if p["division"] == "PROCEDURE"], ["MAIN-PARA"])
        compute = r["statements"][0]
        self.assertEqual((compute["writes"], compute["reads"]), (["WS-TOTAL"], ["WS-TOTAL"]))

    def test_picture_strings(self):
        r = parse_text(fixed(
            A("DATA DIVISION."), A("WORKING-STORAGE SECTION."),
            A("01  WS-AMT    PIC IS ZZ,ZZ9.99."),
            A("01  WS-TBL."),
            B("05  WS-ROW OCCURS 1 TO 10 TIMES DEPENDING ON WS-N"),
            B("        INDEXED BY ROW-IDX PIC X."),
            A("01  WS-N      PIC 99 VALUE 10."),
            A("01  WS-ALT    REDEFINES WS-N PIC XX."),
        ))
        self.assertEqual(by_name(r["data_items"], "WS-AMT")["picture"], "ZZ,ZZ9.99")
        row = by_name(r["data_items"], "WS-ROW")
        self.assertEqual(row["occurs"], {"min": 1, "max": 10, "depending_on": "WS-N", "keys": [],
                                         "indexed_by": ["ROW-IDX"]})
        self.assertEqual(row["picture"], "X")
        self.assertEqual(by_name(r["data_items"], "WS-ALT")["redefines"], "WS-N")
        self.assertEqual(r["unresolved"], [])


class LegacyQuirksTest(unittest.TestCase):
    def test_comment_entry_with_apostrophe(self):
        r = parse_text(fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. T."),
            A("AUTHOR. J. SMITH, DON'T EDIT."),
            B("SECOND LINE OF THE AUTHOR ENTRY 'X."),
            A("DATE-WRITTEN. 01/02/1989."),
            A("PROCEDURE DIVISION."), A("MAIN-PARA."), B("GOBACK."),
        ))
        self.assertEqual([p["name"] for p in r["paragraphs"] if p["division"] == "IDENTIFICATION"],
                         ["PROGRAM-ID", "AUTHOR", "DATE-WRITTEN"])
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["status"], "ok")

    def test_device_names_and_length_of(self):
        r = parse_text(fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. T."),
            A("DATA DIVISION."), A("WORKING-STORAGE SECTION."),
            A("01  WS-A PIC X(5)."), A("01  WS-N PIC 99."),
            A("PROCEDURE DIVISION."), A("MAIN-PARA."),
            B("ACCEPT WS-A FROM CONSOLE"),
            B("MOVE LENGTH OF WS-A TO WS-N"),
            B("DISPLAY WS-A UPON SYSOUT"),
            B("GOBACK."),
        ))
        self.assertEqual(r["unresolved"], [])
        self.assertEqual(r["statements"][1]["reads"], ["WS-A"])


class ProcedureAnalysisTest(unittest.TestCase):
    def parse_proc(self, *stmts, data=()):
        return parse_text(fixed(
            A("IDENTIFICATION DIVISION."), A("PROGRAM-ID. T."),
            A("DATA DIVISION."), A("WORKING-STORAGE SECTION."),
            *[A(d) for d in data],
            A("PROCEDURE DIVISION."), A("MAIN-PARA."),
            *[B(s) for s in stmts], B("GOBACK."),
            A("OTHER-PARA."), B("EXIT."),
        ))

    def test_arithmetic_receivers(self):
        r = self.parse_proc(
            "ADD WS-A TO WS-B GIVING WS-C",
            "SUBTRACT WS-A FROM WS-B",
            "MULTIPLY WS-A BY WS-B",
            "DIVIDE WS-A INTO WS-B GIVING WS-C REMAINDER WS-D",
            "COMPUTE WS-C ROUNDED = WS-A * WS-B",
            data=["01 WS-A PIC 9.", "01 WS-B PIC 9.", "01 WS-C PIC 9.", "01 WS-D PIC 9."],
        )
        got = [(s["verb"], s["writes"]) for s in r["statements"][:5]]
        self.assertEqual(got, [
            ("ADD", ["WS-C"]), ("SUBTRACT", ["WS-B"]), ("MULTIPLY", ["WS-B"]),
            ("DIVIDE", ["WS-C", "WS-D"]), ("COMPUTE", ["WS-C"]),
        ])

    def test_subscripts_are_reads(self):
        r = self.parse_proc(
            "MOVE WS-X TO WS-T (WS-I)",
            data=["01 WS-X PIC 9.", "01 WS-I PIC 9.", "01 WS-TBL.", "   05 WS-T PIC 9 OCCURS 5."],
        )
        move = r["statements"][0]
        self.assertEqual(move["writes"], ["WS-T"])
        self.assertEqual(move["reads"], ["WS-X", "WS-I"])

    def test_perform_thru_and_inline_perform(self):
        r = self.parse_proc(
            "PERFORM MAIN-PARA THRU OTHER-PARA",
            "PERFORM VARYING WS-I FROM 1 BY 1 UNTIL WS-I > 3",
            "    DISPLAY WS-I",
            "END-PERFORM",
            "PERFORM 3 TIMES",
            "    CONTINUE",
            "END-PERFORM",
            data=["01 WS-I PIC 9."],
        )
        stmts = r["statements"]
        self.assertEqual(stmts[0]["targets"], ["MAIN-PARA", "OTHER-PARA"])
        self.assertEqual((stmts[1]["targets"], stmts[1]["writes"]), ([], ["WS-I"]))
        self.assertEqual(r["unresolved"], [])

    def test_call_and_exec_sql(self):
        r = self.parse_proc(
            "CALL 'SUBPGM' USING WS-A",
            "EXEC SQL SELECT 1 INTO :WS-A FROM SYSIBM.SYSDUMMY1 END-EXEC",
            data=["01 WS-A PIC 9."],
        )
        self.assertEqual(r["statements"][0]["calls"], [{"program": "SUBPGM", "dynamic": False}])
        self.assertEqual(r["statements"][1]["verb"], "EXEC SQL")
        self.assertEqual(r["unsupported"][0]["construct"], "exec-sql")
        self.assertEqual(r["status"], "partial")

    def test_scope_terminator_does_not_extend_statement_span(self):
        r = self.parse_proc(
            "IF WS-A = 1",
            "    MOVE 2 TO WS-A",
            "ELSE",
            "    MOVE 3 TO WS-A",
            "END-IF",
            data=["01 WS-A PIC 9."],
        )
        spans = [(s["verb"], s["start_line"], s["end_line"], s["text"]) for s in r["statements"][:4]]
        self.assertEqual(spans, [
            ("IF", 8, 8, "IF WS-A = 1"), ("MOVE", 9, 9, "MOVE 2 TO WS-A"),
            ("ELSE", 10, 10, "ELSE"), ("MOVE", 11, 11, "MOVE 3 TO WS-A"),
        ])

    def test_exit_perform_is_one_statement(self):
        r = self.parse_proc("PERFORM UNTIL 1 = 1", "    EXIT PERFORM", "END-PERFORM")
        self.assertEqual([s["verb"] for s in r["statements"]][:2], ["PERFORM", "EXIT"])


class InterfaceTest(unittest.TestCase):
    def test_adapter_registry(self):
        self.assertEqual(parser_for_path("x/PROG.CBL").language, "cobol")
        self.assertIsNone(parser_for_path("x/prog.f90"))

    def test_cli_outputs_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main([os.path.join(FIXTURES, "acctstat.cob"), "--base-dir", ROOT, "--compact"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["program_id"], "ACCTSTAT")


if __name__ == "__main__":
    unittest.main()
