<?php
// Copy to config.php and replace the token. Required when the site is reachable from the internet
// or sits behind a reverse proxy/tunnel. The example value below is rejected on purpose.
// Without a real ADMIN_TOKEN, only a direct 127.0.0.1 browser may change settings or run scans/AI.
define('ADMIN_TOKEN', 'change-me-to-a-long-random-string');
// Optional: keep data (API keys, alerts) outside the web root.
// define('DATA_DIR', '/home/you/spx-data');
