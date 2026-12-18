-- Parameters: database, native spool path and full/log category are bound by the SDK.
DECLARE @database sysname = ?, @path nvarchar(4000) = ?, @kind varchar(4) = ?;
