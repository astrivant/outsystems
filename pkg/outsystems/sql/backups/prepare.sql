-- Explicit operator admission establishes FULL recovery; the next full backup starts the chain.
IF DB_ID(@database) IS NULL THROW 51001, 'The source database is absent.', 1;
DECLARE @statement nvarchar(max) = N'ALTER DATABASE ' + QUOTENAME(@database) + N' SET RECOVERY FULL';
EXEC sys.sp_executesql @statement;
