// Bundled demo sample. Files are keyed by the bare filename because that is
// the name the API uses in every response (evidence, data items, COPY links).
// COPY AUDIT-TRAIL is deliberately left without a COPYBOOK so the demo shows
// how an unresolved dependency is reported.
export const SAMPLE = {
  folder: "sample-cobol",
  program: "account.cob",
  files: {
    "account.cob": `       IDENTIFICATION DIVISION.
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
           STOP RUN.
`,
    "account-copy.cpy": `       01  WS-ACCOUNT-RECORD.
           05 WS-ACCT-ID        PIC 9(6).
           05 WS-ACTIVE-FLAG    PIC X(1).
           05 WS-ACCT-STATUS    PIC X(10).
`,
  },
};

export const DEFAULT_QUESTION = "Where is account status set?";
export const DEFAULT_EDIT_REQUEST =
  "Mark inactive accounts CLOSED instead of INACTIVE. Keep the ELSE branch unchanged.";
