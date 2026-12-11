export const SAMPLE_FILES = {
  "sample-cobol/account.cob": `       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCOUNT-STATUS.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY ACCOUNT-COPY.
       PROCEDURE DIVISION.
       CHECK-ACCOUNT-PARA.
           IF WS-ACTIVE-FLAG = 'N'
               MOVE 'INACTIVE' TO WS-ACCT-STATUS
           ELSE
               MOVE 'ACTIVE' TO WS-ACCT-STATUS
           END-IF.
           STOP RUN.`,
  "sample-cobol/account-copy.cpy": `       01  WS-ACCOUNT-RECORD.
           05 WS-ACCT-ID        PIC 9(6).
           05 WS-ACTIVE-FLAG    PIC X(1).
           05 WS-ACCT-STATUS    PIC X(10).`,
};

export const MOCK_CHAT_RESPONSE = {
  answer:
    "WS-ACCT-STATUS is set in CHECK-ACCOUNT-PARA based on WS-ACTIVE-FLAG. Both data items are defined in the resolved COPYBOOK account-copy.cpy.",
  evidence: [
    {
      file: "sample-cobol/account.cob",
      start_line: 8,
      end_line: 12,
      symbol: "CHECK-ACCOUNT-PARA",
      parser_status: "resolved",
    },
    {
      file: "sample-cobol/account-copy.cpy",
      start_line: 3,
      end_line: 4,
      symbol: "WS-ACCT-STATUS",
      parser_status: "resolved (via COPY ACCOUNT-COPY)",
    },
  ],
  warnings: ["Fixture mode: Connect to FastAPI /api/chat for live AI responses."],
};

export const MOCK_PATCH_PROPOSAL = {
  target_file: "sample-cobol/account.cob",
  target_span: { start_line: 8, end_line: 10 },
  original_hash: "a3f9c2e1b4d8...",
  proposed_replacement: `           IF WS-ACTIVE-FLAG = 'N'
               MOVE 'CLOSED' TO WS-ACCT-STATUS`,
  unified_diff: `--- a/sample-cobol/account.cob
+++ b/sample-cobol/account.cob
@@ -8,3 +8,3 @@
            IF WS-ACTIVE-FLAG = 'N'
-               MOVE 'INACTIVE' TO WS-ACCT-STATUS
+               MOVE 'CLOSED' TO WS-ACCT-STATUS`,
  test_fixture: {
    input_setup: "Initialize WS-ACTIVE-FLAG = 'N' and WS-ACCT-ID = 100245.",
    expected_behavior: "WS-ACCT-STATUS is updated to 'CLOSED' instead of 'INACTIVE'.",
    assertions_or_steps: [
      "Assert WS-ACCT-STATUS equals 'CLOSED' when WS-ACTIVE-FLAG = 'N'.",
      "Assert WS-ACCT-STATUS remains 'ACTIVE' when WS-ACTIVE-FLAG = 'Y'.",
    ],
  },
  validation: {
    reparse_status: "passed",
    compiler_available: false,
    check_status: "unavailable",
    messages: [
      "Re-parse passed on COBOL subset.",
      "COBOL compiler/test runner (cobc) is unavailable in this environment.",
    ],
  },
};