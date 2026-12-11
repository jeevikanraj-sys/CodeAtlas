      *****************************************************************
      * ACCTSTAT - mark long-inactive accounts                         
      * CodeAtlas parser test fixture                                  
      *****************************************************************
       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTSTAT.
       AUTHOR. BEYOND BINARY.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCOUNT-FILE ASSIGN TO 'ACCOUNTS.DAT'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-FILE-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  ACCOUNT-FILE.
           COPY ACCTMISS.
       WORKING-STORAGE SECTION.
       01  WS-FILE-STATUS            PIC XX.
               88  WS-FILE-OK            VALUE '00'.
               88  WS-END-OF-FILE        VALUE '10'.
       01  WS-COUNTERS.
               05  WS-READ-COUNT         PIC 9(5) COMP-3 VALUE ZERO.
               05  WS-CLOSED-COUNT       PIC 9(5) COMP-3 VALUE ZERO.
       01  WS-INACTIVE-LIMIT         PIC S9(4) COMP VALUE 365.
       01  WS-LAST-STATUS            PIC X.
       PROCEDURE DIVISION.
       0000-MAIN.
           PERFORM 1000-INITIALIZE
           PERFORM 2000-PROCESS-ACCOUNT UNTIL WS-END-OF-FILE
           PERFORM 9000-FINALIZE
           STOP RUN.
       1000-INITIALIZE.
           OPEN INPUT ACCOUNT-FILE
           PERFORM 8000-READ-ACCOUNT.
       2000-PROCESS-ACCOUNT.
           ADD 1 TO WS-READ-COUNT
           EVALUATE TRUE
               WHEN ACCT-DAYS-INACTIVE > WS-INACTIVE-LIMIT
                   SET ACCT-INACTIVE TO TRUE
                   ADD 1 TO WS-CLOSED-COUNT
               WHEN OTHER
                   SET ACCT-ACTIVE TO TRUE
           END-EVALUATE
           MOVE ACCT-STATUS TO WS-LAST-STATUS
           PERFORM 8000-READ-ACCOUNT.
       8000-READ-ACCOUNT.
           READ ACCOUNT-FILE
               AT END SET WS-END-OF-FILE TO TRUE
           END-READ.
       9000-FINALIZE.
           CLOSE ACCOUNT-FILE
           DISPLAY 'ACCOUNTS READ:   ' WS-READ-COUNT
           DISPLAY 'ACCOUNTS CLOSED: ' WS-CLOSED-COUNT.
