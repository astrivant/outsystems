-- Parameters: @read_password and @write_password are bound by the bootstrap client.
-- The master connection owns database/login creation; retries preserve existing inventory.
IF DB_ID(N'outsystems') IS NULL
BEGIN
    EXEC(N'CREATE DATABASE outsystems');
    ALTER DATABASE outsystems SET RECOVERY FULL;
END;
DECLARE @statement nvarchar(max);
IF SUSER_ID(N'relay_read') IS NULL
    SET @statement = N'CREATE LOGIN relay_read WITH PASSWORD = ' + QUOTENAME(@read_password, '''');
ELSE SET @statement = N'ALTER LOGIN relay_read WITH PASSWORD = ' + QUOTENAME(@read_password, '''');
EXEC sys.sp_executesql @statement;
IF SUSER_ID(N'relay_write') IS NULL
    SET @statement = N'CREATE LOGIN relay_write WITH PASSWORD = ' + QUOTENAME(@write_password, '''');
ELSE SET @statement = N'ALTER LOGIN relay_write WITH PASSWORD = ' + QUOTENAME(@write_password, '''');
EXEC sys.sp_executesql @statement;
