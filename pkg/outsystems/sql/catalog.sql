-- The read cache stores this complete synthetic catalog response.
SELECT Id AS id, Stock AS stock FROM dbo.Inventory ORDER BY Id FOR JSON PATH;
