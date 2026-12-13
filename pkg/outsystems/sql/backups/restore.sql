-- Parameters include a checked file relocation map and an explicit replacement decision.
DECLARE @moves nvarchar(max) = N'', @statement nvarchar(max);
SELECT @moves = @moves + N', MOVE N''' + REPLACE(logical_name, '''', '''''')
    + N''' TO N''' + REPLACE(physical_name, '''', '''''') + N''''
FROM OPENJSON(@mapping) WITH (logical_name nvarchar(128), physical_name nvarchar(4000));
IF @kind = 'full'
BEGIN
    IF DB_ID(@database) IS NOT NULL AND @replace = 0 THROW 51004, 'Explicit replacement approval is required.', 1;
    IF EXISTS (SELECT 1 FROM sys.databases WHERE name = @database AND state_desc = 'ONLINE')
    BEGIN
        SET @statement = N'ALTER DATABASE ' + QUOTENAME(@database) + N' SET SINGLE_USER WITH ROLLBACK IMMEDIATE';
        EXEC sys.sp_executesql @statement;
    END;
    SET @statement = N'RESTORE DATABASE ' + QUOTENAME(@database) + N' FROM DISK = @file WITH NORECOVERY, CHECKSUM'
        + @moves + CASE WHEN @replace = 1 THEN N', REPLACE' ELSE N'' END;
END
ELSE SET @statement = N'RESTORE LOG ' + QUOTENAME(@database) + N' FROM DISK = @file WITH NORECOVERY, CHECKSUM';
EXEC sys.sp_executesql @statement, N'@file nvarchar(4000)', @file = @path;
