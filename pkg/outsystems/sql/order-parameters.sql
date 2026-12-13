-- DB-API positional arguments become the same typed parameters used by IIS.
DECLARE @request uniqueidentifier = ?, @item nvarchar(32) = ?;
