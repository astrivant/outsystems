-- Native headers preserve exact LSN and recovery-fork metadata for archive validation.
RESTORE HEADERONLY FROM DISK = @path;
