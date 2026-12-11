      * ACCTREC - account master record                                
       01  ACCOUNT-RECORD.
               05  ACCT-NUMBER               PIC X(10).
               05  ACCT-NAME                 PIC X(30).
               05  ACCT-BALANCE              PIC S9(9)V99 COMP-3.
               05  ACCT-DAYS-INACTIVE        PIC 9(4).
               05  ACCT-STATUS               PIC X.
                   88  ACCT-ACTIVE           VALUE 'A'.
                   88  ACCT-INACTIVE         VALUE 'I'.
                   88  ACCT-CLOSED           VALUE 'C'.
               05  FILLER                    PIC X(5).
