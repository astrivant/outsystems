-- Bind every destructive fixture query to its uniquely owned SQL instance first.
SELECT CONVERT(nvarchar(128), SERVERPROPERTY('InstanceName'));
