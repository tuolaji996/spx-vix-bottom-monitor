<?php
// Copy to config.php. Required when the PHP version is reachable from the internet:
// without ADMIN_TOKEN, only requests from 127.0.0.1 may change settings or run scans/AI.
define('ADMIN_TOKEN', 'change-me-to-a-long-random-string');
// Optional: keep data (API keys, alerts) outside the web root.
// define('DATA_DIR', '/home/you/spx-data');
