-- One serialized browser test owns this reset on its dedicated instance.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
DELETE FROM dbo.WorkReceipts;
DELETE FROM dbo.Orders;
UPDATE dbo.Inventory SET Stock = CASE Id WHEN N'airwave' THEN 12 WHEN N'link' THEN 8 WHEN N'field' THEN 5 END;
COMMIT TRANSACTION;
