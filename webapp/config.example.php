<?php
// Copy to config.php and replace the token. Required when the site is reachable from the internet
// or sits behind a reverse proxy/tunnel. The example value below is rejected on purpose.
// Without a real ADMIN_TOKEN, only a direct 127.0.0.1 browser may change settings or run scans/AI.
define('ADMIN_TOKEN', 'change-me-to-a-long-random-string');
// Optional: keep data (API keys, alerts) outside the web root.
// define('DATA_DIR', '/home/you/spx-data');
// Optional one-click upgrades for a writable official Git checkout. Enable only when the PHP
// process should be allowed to update its application files. Cron can also apply the schedule.
// define('SPX_PHP_GIT_UPDATES', true);

// Level history uses SQLite when the PDO SQLite extension is available, otherwise guarded
// local JSON. SQLite lives outside the web root, in DATA_DIR or the repository's data directory.
//
// Optional remote MySQL. Create a database first and give this user SELECT, INSERT, UPDATE
// and DELETE on the history table. The first connection also needs CREATE if the table is absent.
// The host must match its TLS certificate. Use ssl_ca for a private CA; omit it for a system trust store.
// define('SPX_LEVEL_HISTORY_DB', [
//     'backend' => 'mysql',
//     'host' => 'mysql.example.com',
//     'port' => 3306,
//     'database' => 'spx_monitor',
//     'user' => 'spx_monitor',
//     'password' => 'replace-this',
//     'ssl_ca' => '/home/you/mysql-ca.pem',
// ]);
