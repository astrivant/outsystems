IF DB_ID(@database) IS NULL THROW 51001, 'The source database is absent.', 1;
IF (SELECT recovery_model_desc FROM sys.databases WHERE name = @database) <> 'FULL'
    THROW 51002, 'Configure FULL recovery before starting the recovery chain.', 1;
