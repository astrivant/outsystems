-- Bind role credentials through the DB-API driver; values remain outside SQL source.
DECLARE @read_password nvarchar(128) = ?, @write_password nvarchar(128) = ?;
