-- The bootstrap client selects outsystems before executing this application-only schema.
IF OBJECT_ID(N'dbo.Inventory', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.Inventory (Id nvarchar(32) PRIMARY KEY, Stock int NOT NULL CHECK (Stock >= 0));
    INSERT dbo.Inventory VALUES (N'airwave', 12), (N'link', 8), (N'field', 5);
END;
IF OBJECT_ID(N'dbo.Orders', N'U') IS NULL
    CREATE TABLE dbo.Orders (RequestId uniqueidentifier PRIMARY KEY, ItemId nvarchar(32) NOT NULL REFERENCES dbo.Inventory(Id));
IF OBJECT_ID(N'dbo.WorkReceipts', N'U') IS NULL
    CREATE TABLE dbo.WorkReceipts (
        RequestId uniqueidentifier PRIMARY KEY,
        ItemId nvarchar(32) NOT NULL REFERENCES dbo.Inventory(Id),
        Accepted bit NOT NULL,
        Stock int NOT NULL CHECK (Stock >= 0)
    );
IF USER_ID(N'relay_read') IS NULL CREATE USER relay_read FOR LOGIN relay_read;
IF USER_ID(N'relay_write') IS NULL CREATE USER relay_write FOR LOGIN relay_write;
GRANT SELECT ON dbo.Inventory TO relay_read;
GRANT SELECT ON dbo.Inventory TO relay_write;
GRANT UPDATE (Stock) ON dbo.Inventory TO relay_write;
GRANT SELECT, INSERT ON dbo.Orders TO relay_write;
GRANT SELECT ON dbo.WorkReceipts TO relay_read;
GRANT SELECT, INSERT ON dbo.WorkReceipts TO relay_write;
-- Preserve pre-receipt orders without replaying their stock effect.
-- Their first receipt records inventory at upgrade time; earlier commit-time stock was absent.
INSERT dbo.WorkReceipts (RequestId, ItemId, Accepted, Stock)
SELECT old.RequestId, old.ItemId, 1, inventory.Stock
FROM dbo.Orders AS old JOIN dbo.Inventory AS inventory ON inventory.Id = old.ItemId
WHERE NOT EXISTS (SELECT 1 FROM dbo.WorkReceipts AS receipt WHERE receipt.RequestId = old.RequestId);

-- Stock corrections have a separate idempotency scope and preserve rejected decisions.
IF OBJECT_ID(N'dbo.InventoryAdjustments', N'U') IS NULL
    CREATE TABLE dbo.InventoryAdjustments (
        RequestId uniqueidentifier PRIMARY KEY,
        ItemId nvarchar(32) NOT NULL REFERENCES dbo.Inventory(Id),
        Delta int NOT NULL CHECK (Delta <> 0 AND Delta BETWEEN -1000000 AND 1000000),
        Accepted bit NOT NULL,
        Stock int NOT NULL CHECK (Stock >= 0)
    );
GRANT SELECT ON dbo.InventoryAdjustments TO relay_read;
GRANT SELECT, INSERT ON dbo.InventoryAdjustments TO relay_write;
