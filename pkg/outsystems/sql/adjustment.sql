-- Inputs: @request uniqueidentifier, @item nvarchar(32), @delta int, bound by the caller.
-- Receipt-range and inventory-row locks serialize retries and stock effects in one transaction.
SET XACT_ABORT ON;
SET NOCOUNT ON;
BEGIN TRANSACTION;
DECLARE @existing nvarchar(32), @previous int, @accepted bit, @stock int;
SELECT @existing = ItemId, @previous = Delta, @accepted = Accepted, @stock = Stock
FROM dbo.InventoryAdjustments WITH (UPDLOCK, HOLDLOCK) WHERE RequestId = @request;
IF @existing IS NOT NULL
BEGIN
    COMMIT TRANSACTION;
    IF @existing <> @item OR @previous <> @delta THROW 50002, 'Retry payload differs.', 1;
    IF @accepted = 0 THROW 50001, 'Stock boundary exceeded.', 1;
    SELECT @stock;
    RETURN;
END;
SELECT @stock = Stock FROM dbo.Inventory WITH (UPDLOCK, HOLDLOCK) WHERE Id = @item;
IF @stock IS NULL THROW 50002, 'Unknown item.', 1;
IF @delta = 0 OR @delta NOT BETWEEN -1000000 AND 1000000 THROW 50002, 'Invalid adjustment.', 1;
IF CONVERT(bigint, @stock) + @delta NOT BETWEEN 0 AND 2147483647
BEGIN
    INSERT dbo.InventoryAdjustments VALUES (@request, @item, @delta, 0, @stock);
    COMMIT TRANSACTION;
    THROW 50001, 'Stock boundary exceeded.', 1;
END;
UPDATE dbo.Inventory SET Stock = Stock + @delta WHERE Id = @item;
SET @stock = @stock + @delta;
INSERT dbo.InventoryAdjustments VALUES (@request, @item, @delta, 1, @stock);
COMMIT TRANSACTION;
SELECT @stock;
