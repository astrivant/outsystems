-- Keep the session lock across native backup, archive publication and checkpoint CAS.
DECLARE @resource nvarchar(255) = N'outsystems-recovery:' + @database, @result int;
EXEC @result = sys.sp_getapplock @Resource = @resource, @LockMode = 'Exclusive', @LockOwner = 'Session', @LockTimeout = 0;
IF @result < 0 THROW 51000, 'A recovery operation already owns this database.', 1;
