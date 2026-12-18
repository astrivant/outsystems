-- Return the persisted transaction effects independently of the IIS response.
SELECT JSON_QUERY((SELECT Id AS id, Stock AS stock FROM dbo.Inventory ORDER BY Id FOR JSON PATH)) AS inventory,
    (SELECT COUNT(*) FROM dbo.Orders) AS orders
FOR JSON PATH, WITHOUT_ARRAY_WRAPPER;
