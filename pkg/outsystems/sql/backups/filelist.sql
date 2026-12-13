-- Read logical file identities before selecting explicit target locations during restore.
RESTORE FILELISTONLY FROM DISK = @path;
