-- Recovery follows the complete validated chain; the database then returns to multi-user mode.
DECLARE @statement nvarchar(max) = N'RESTORE DATABASE ' + QUOTENAME(@database) + N' WITH RECOVERY';
EXEC sys.sp_executesql @statement;
SET @statement = N'ALTER DATABASE ' + QUOTENAME(@database) + N' SET MULTI_USER';
EXEC sys.sp_executesql @statement;
