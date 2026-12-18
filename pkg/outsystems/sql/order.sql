-- Parameters: @request uniqueidentifier and @item nvarchar(32), bound by the client.
-- A durable receipt fixes the result before delivery acknowledgement or any replay.
SET XACT_ABORT ON;
SET NOCOUNT ON;
BEGIN TRANSACTION;
DECLARE @existing nvarchar(32), @accepted bit, @stock int;
SELECT @existing = ItemId, @accepted = Accepted, @stock = Stock
FROM dbo.WorkReceipts WITH (UPDLOCK, HOLDLOCK) WHERE RequestId = @request;
IF @existing IS NOT NULL
BEGIN
    COMMIT TRANSACTION;
    IF @existing <> @item THROW 50002, 'Retry identity belongs to another item.', 1;
    IF @accepted = 0 THROW 50001, 'Inventory unavailable.', 1;
    SELECT @stock;
    RETURN;
END;
UPDATE dbo.Inventory SET Stock = Stock - 1 WHERE Id = @item AND Stock > 0;
IF @@ROWCOUNT = 0
BEGIN
    INSERT dbo.WorkReceipts VALUES (@request, @item, 0, 0);
    COMMIT TRANSACTION;
    THROW 50001, 'Inventory unavailable.', 1;
END;
SELECT @stock = Stock FROM dbo.Inventory WHERE Id = @item;
INSERT dbo.Orders VALUES (@request, @item);
INSERT dbo.WorkReceipts VALUES (@request, @item, 1, @stock);
COMMIT TRANSACTION;
SELECT @stock;
