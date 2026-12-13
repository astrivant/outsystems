-- Receipts bypass the cache and come from the writable primary.
SELECT CONVERT(nvarchar(36), RequestId) AS request_id, ItemId AS item_id,
    Accepted AS accepted, Stock AS stock
FROM dbo.WorkReceipts WHERE RequestId = @request FOR JSON PATH;
