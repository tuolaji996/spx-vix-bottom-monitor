<?php
// PDO storage for recorded Level observations. The SQL schema is shared with level_store.py.
declare(strict_types=1);

function spx_level_storage_config(): array {
    if (defined('SPX_LEVEL_HISTORY_DB')) {
        $config = SPX_LEVEL_HISTORY_DB;
        if (!is_array($config) || !in_array($config['backend'] ?? null, ['sqlite', 'mysql', 'json'], true)) {
            throw new RuntimeException('Invalid Level history storage configuration');
        }
        return $config;
    }
    $sqlite = class_exists(PDO::class) && in_array('sqlite', PDO::getAvailableDrivers(), true);
    return ['backend' => $sqlite ? 'sqlite' : 'json'];
}

function spx_history_sqlite_path(): string {
    $directory = defined('DATA_DIR') ? DATA_DIR : dirname(__DIR__, 2) . '/data';
    if (!is_dir($directory) && !@mkdir($directory, 0700, true) && !is_dir($directory)) {
        throw new RuntimeException('Could not create the Level history directory');
    }
    $directory = realpath($directory);
    $documentRoot = $_SERVER['DOCUMENT_ROOT'] ?? '';
    $roots = [realpath(dirname(__DIR__)), $documentRoot !== '' ? realpath($documentRoot) : false];
    foreach ($roots as $root) {
        if ($root && $directory && ($directory === $root || str_starts_with($directory, $root . DIRECTORY_SEPARATOR))) {
            throw new RuntimeException('SQLite Level history requires a data directory outside the web root');
        }
    }
    if (!$directory) throw new RuntimeException('Invalid Level history directory');
    return $directory . DIRECTORY_SEPARATOR . 'level-history.sqlite3';
}

function spx_pdo_mysql_attr(string $name): int {
    $modern = 'Pdo\\Mysql::ATTR_' . $name;
    return defined($modern) ? constant($modern) : constant('PDO::MYSQL_ATTR_' . $name);
}

function spx_connect_history_mysql(array $config): PDO {
    $host = $config['host'] ?? '';
    $database = $config['database'] ?? '';
    $port = $config['port'] ?? 3306;
    if (!is_string($host) || !preg_match('/^[a-z0-9.:-]+$/iD', $host)
        || !is_string($database) || $database === '' || preg_match('/[;\x00-\x1f]/', $database)
        || !is_int($port) || $port < 1 || $port > 65535) {
        throw new RuntimeException('Invalid MySQL Level history connection settings');
    }
    $flags = [PDO::ATTR_TIMEOUT => 4, PDO::ATTR_EMULATE_PREPARES => false,
        spx_pdo_mysql_attr('SSL_VERIFY_SERVER_CERT') => true, spx_pdo_mysql_attr('MULTI_STATEMENTS') => false];
    $ca = $config['ssl_ca'] ?? '';
    if (!$ca && function_exists('openssl_get_cert_locations')) {
        $locations = openssl_get_cert_locations();
        $ca = ini_get('openssl.cafile') ?: (getenv($locations['default_cert_file_env']) ?: $locations['default_cert_file']);
    }
    if (!is_string($ca) || !is_readable($ca) || !is_file($ca)) {
        throw new RuntimeException('A readable CA bundle is required for MySQL Level history');
    }
    $flags[spx_pdo_mysql_attr('SSL_CA')] = $ca;
    $dsn = "mysql:host=$host;port=$port;dbname=$database;charset=utf8mb4";
    $db = new PDO($dsn, $config['user'] ?? '', $config['password'] ?? '', $flags);
    $tls = $db->query("SHOW SESSION STATUS LIKE 'Ssl_cipher'")->fetch(PDO::FETCH_NUM);
    if (empty($tls[1])) throw new RuntimeException('MySQL Level history requires TLS');
    return $db;
}

function spx_level_database(array $config): PDO {
    static $db = null;
    if ($db !== null) return $db;
    if ($config['backend'] === 'mysql') {
        $connection = spx_connect_history_mysql($config);
        try {
            $connection->query('SELECT 1 FROM spx_level_history WHERE 1=0')->closeCursor();
        } catch (PDOException $e) {
            if ((int)($e->errorInfo[1] ?? 0) !== 1146) throw $e;
            $connection->exec('CREATE TABLE IF NOT EXISTS spx_level_history (
                session_date DATE NOT NULL PRIMARY KEY, observed_at BIGINT NOT NULL, payload LONGTEXT NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4');
        }
    } else {
        $path = spx_history_sqlite_path();
        if (is_link($path)) throw new RuntimeException('SQLite Level history path may not be a symbolic link');
        $mask = umask(0077);
        try {
            $connection = new PDO('sqlite:' . $path, null, null, [PDO::ATTR_TIMEOUT => 5]);
            if (!chmod($path, 0600)) throw new RuntimeException('Could not protect the SQLite Level history file');
            $connection->exec('CREATE TABLE IF NOT EXISTS spx_level_history (
                session_date TEXT NOT NULL PRIMARY KEY, observed_at INTEGER NOT NULL, payload TEXT NOT NULL
            )');
        } finally {
            umask($mask);
        }
    }
    return $db = $connection;
}

function spx_read_level_database(array $config, string $cutoff, string $today): array {
    $query = spx_level_database($config)->prepare('SELECT payload FROM spx_level_history
        WHERE session_date BETWEEN ? AND ? ORDER BY session_date DESC');
    $query->execute([$cutoff, $today]);
    return array_map(fn($row) => json_decode($row, true, 512, JSON_THROW_ON_ERROR), $query->fetchAll(PDO::FETCH_COLUMN));
}

function spx_retain_level_database(array $config, string $cutoff, array $observations): void {
    $db = spx_level_database($config);
    $db->beginTransaction();
    try {
        if ($observations) {
            $insert = 'INSERT INTO spx_level_history (session_date, observed_at, payload) VALUES (?, ?, ?)';
            $insert .= $config['backend'] === 'mysql'
                ? ' ON DUPLICATE KEY UPDATE payload=IF(VALUES(observed_at)>observed_at, VALUES(payload), payload),
                    observed_at=GREATEST(observed_at, VALUES(observed_at))'
                : ' ON CONFLICT(session_date) DO UPDATE SET observed_at=excluded.observed_at, payload=excluded.payload
                    WHERE excluded.observed_at > spx_level_history.observed_at';
            $write = $db->prepare($insert);
            foreach ($observations as $row) {
                $at = spx_history_time($row['at'] ?? null);
                if ($at) $write->execute([$row['date'], $at->getTimestamp(), json_encode($row, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)]);
            }
        }
        $delete = $db->prepare('DELETE FROM spx_level_history WHERE session_date < ?');
        $delete->execute([$cutoff]);
        $db->commit();
    } catch (Throwable $e) {
        if ($db->inTransaction()) $db->rollBack();
        throw $e;
    }
}
