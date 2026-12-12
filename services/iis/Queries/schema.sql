-- The bootstrap client selects RelayLab before executing this application-only schema.
IF OBJECT_ID(N'dbo.Inventory', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Inventory (Id nvarchar(32) PRIMARY KEY, Stock int NOT NULL CHECK (Stock >= 0));
    INSERT dbo.Inventory VALUES (N'airwave', 12), (N'link', 8), (N'field', 5);
END;
IF OBJECT_ID(N'dbo.Orders', N'U') IS NULL
    CREATE TABLE dbo.Orders (RequestId uniqueidentifier PRIMARY KEY, ItemId nvarchar(32) NOT NULL REFERENCES dbo.Inventory(Id));
IF USER_ID(N'relay_read') IS NULL CREATE USER relay_read FOR LOGIN relay_read;
IF USER_ID(N'relay_write') IS NULL CREATE USER relay_write FOR LOGIN relay_write;
GRANT SELECT ON dbo.Inventory TO relay_read;
GRANT SELECT ON dbo.Inventory TO relay_write;
GRANT UPDATE (Stock) ON dbo.Inventory TO relay_write;
GRANT SELECT, INSERT ON dbo.Orders TO relay_write;
