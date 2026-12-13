-- Evaluate effective SQL grants under each actual application login.
EXECUTE AS LOGIN = 'relay_read';
IF HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'SELECT') <> 1 THROW 51000, 'Read access is required.', 1;
IF HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'UPDATE') <> 0 THROW 51000, 'Read login has excessive grants.', 1;
IF HAS_PERMS_BY_NAME('dbo.Orders', 'OBJECT', 'INSERT') <> 0 THROW 51000, 'Read login has excessive grants.', 1;
REVERT;
EXECUTE AS LOGIN = 'relay_write';
IF HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'SELECT') <> 1 THROW 51000, 'Writer read access is required.', 1;
IF HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'UPDATE', 'Stock', 'COLUMN') <> 1 THROW 51000, 'Stock update is required.', 1;
IF HAS_PERMS_BY_NAME('dbo.Orders', 'OBJECT', 'INSERT') <> 1 THROW 51000, 'Order insert is required.', 1;
IF HAS_PERMS_BY_NAME('dbo.Inventory', 'OBJECT', 'DELETE') <> 0 THROW 51000, 'Write login has excessive grants.', 1;
REVERT;
