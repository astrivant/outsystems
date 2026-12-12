-- Inputs: @request uniqueidentifier, @item nvarchar(32). Retry identity and stock change share one transaction.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
DECLARE @existing nvarchar(32);
SELECT @existing = ItemId FROM dbo.Orders WITH (UPDLOCK, HOLDLOCK) WHERE RequestId = @request;
IF @existing IS NULL
BEGIN
    UPDATE dbo.Inventory SET Stock = Stock - 1 WHERE Id = @item AND Stock > 0;
    IF @@ROWCOUNT = 0 THROW 50001, 'Synthetic item unavailable', 1;
    INSERT dbo.Orders (RequestId, ItemId) VALUES (@request, @item);
END
ELSE IF @existing <> @item
    THROW 50002, 'Retry identity belongs to another item', 1;
SELECT Stock FROM dbo.Inventory WHERE Id = @item;
COMMIT TRANSACTION;
