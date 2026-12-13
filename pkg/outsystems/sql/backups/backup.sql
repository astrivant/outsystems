-- A lost completed spool file requires recovery intervention rather than a second log truncation.
IF EXISTS (
    SELECT 1 FROM msdb.dbo.backupset AS b
    JOIN msdb.dbo.backupmediafamily AS m ON m.media_set_id = b.media_set_id
    WHERE m.physical_device_name = @path AND b.database_name = @database
) THROW 51005, 'A completed native spool file is missing; repair the chain before continuing.', 1;
-- SQL Server owns the consistent snapshot and committed transaction-log boundary.
IF @kind = 'full'
    BACKUP DATABASE @database TO DISK = @path WITH INIT, CHECKSUM;
ELSE IF @kind = 'log'
    BACKUP LOG @database TO DISK = @path WITH INIT, CHECKSUM;
ELSE THROW 51003, 'Unsupported native backup type.', 1;
