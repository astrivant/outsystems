-- Reject incomplete or corrupt native files before publication or database replacement.
RESTORE VERIFYONLY FROM DISK = @path WITH CHECKSUM;
