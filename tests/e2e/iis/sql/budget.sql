-- Reserve most of the 16 GiB Windows runner for IIS, Docker and the browsers.
EXEC sp_configure 'show advanced options', 1;
RECONFIGURE;
EXEC sp_configure 'max server memory (MB)', 512;
EXEC sp_configure 'max degree of parallelism', 2;
RECONFIGURE;
