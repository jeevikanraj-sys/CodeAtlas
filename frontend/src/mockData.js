export const SAMPLE_FILES = {
  "sample-cobol/account.cob": `       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCOUNT-STATUS.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY ACCOUNT-COPY.
       COPY AUDIT-TRAIL.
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

export const SAMPLE_METADATA = {
  "sample-cobol/account.cob": {
    language: "COBOL (subset)",
    hash: "a3f9c2e1b4d8",
    copybooks: [
      { name: "ACCOUNT-COPY", file: "sample-cobol/account-copy.cpy", status: "resolved" },
      { name: "AUDIT-TRAIL", file: null, status: "unresolved" },
    ],
  },
  "sample-cobol/account-copy.cpy": {
    language: "COBOL COPYBOOK",
    hash: "7d21e804c19a",
    copybooks: [],
  },
};

export const MOCK_CHAT_RESPONSE = {
  answer:
    "WS-ACCT-STATUS is assigned inside CHECK-ACCOUNT-PARA based on WS-ACTIVE-FLAG. Both data items are defined in the resolved COPYBOOK account-copy.cpy.",
  inference_note:
    "Inference: Setting inactive accounts to CLOSED only requires updating line 10, assuming downstream audit jobs accept 'CLOSED'.",
  evidence: [
    {
      file: "sample-cobol/account.cob",
      start_line: 8,
      end_line: 13,
      symbol: "CHECK-ACCOUNT-PARA",
      excerpt: "IF WS-ACTIVE-FLAG = 'N' -> MOVE 'INACTIVE' TO WS-ACCT-STATUS",
      parser_status: "resolved",
    },
    {
      file: "sample-cobol/account-copy.cpy",
      start_line: 3,
      end_line: 4,
      symbol: "WS-ACCT-STATUS (DATA DIVISION)",
      excerpt: "05 WS-ACCT-STATUS PIC X(10).",
      parser_status: "resolved (via COPY ACCOUNT-COPY)",
    },
  ],
  warnings: [
    "Unresolved COPYBOOK: AUDIT-TRAIL (line 6) was not found in the uploaded repository.",
  ],
};

export const MOCK_PATCH_PROPOSAL = {
  target_file: "sample-cobol/account.cob",
  target_span: { start_line: 9, end_line: 11 },
  original_hash: "a3f9c2e1b4d8",
  diff_lines: [
    { type: "context", num: 9, text: "           IF WS-ACTIVE-FLAG = 'N'" },
    { type: "remove", num: 10, text: "               MOVE 'INACTIVE' TO WS-ACCT-STATUS" },
    { type: "add", num: 10, text: "               MOVE 'CLOSED' TO WS-ACCT-STATUS" },
    { type: "context", num: 11, text: "           ELSE" },
  ],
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
      "Re-parse completed on COBOL subset.",
      "Compiler/test runner unavailable. Re-parse completed; external checks were not run.",
    ],
  },
};