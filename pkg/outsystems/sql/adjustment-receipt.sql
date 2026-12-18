-- Input: stable adjustment UUID. Output: zero or one JSON receipt, read from the primary.
SELECT CONVERT(nvarchar(36), RequestId) AS request_id, ItemId AS item_id,
       Delta AS delta, Accepted AS accepted, Stock AS stock
FROM dbo.InventoryAdjustments WHERE RequestId = @request FOR JSON PATH;
