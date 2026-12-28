using Microsoft.Data.Sqlite;

internal static class Storage
{
    internal static SqliteConnection Open()
    {
        var connection = new SqliteConnection("Data Source=stock.db;Default Timeout=10");
        connection.Open();
        return connection;
    }

    internal static void Initialize()
    {
        using var db = Open();
        using var command = db.CreateCommand();
        command.CommandText = """
            CREATE TABLE IF NOT EXISTS stock(sku TEXT PRIMARY KEY, units INTEGER NOT NULL CHECK(units >= 0));
            CREATE TABLE IF NOT EXISTS reservations(id INTEGER PRIMARY KEY, sku TEXT, quantity INTEGER, state TEXT);
            CREATE TABLE IF NOT EXISTS history(seq INTEGER PRIMARY KEY, id INTEGER, sku TEXT, action TEXT);
            INSERT OR IGNORE INTO stock VALUES ('A12',100), ('B34',2);
            """;
        command.ExecuteNonQuery();
    }

    internal static SqliteCommand Sql(this SqliteConnection db, string sql,
        SqliteTransaction? tx = null, params (string Key, object Value)[] args)
    {
        var cmd = db.CreateCommand();
        cmd.Transaction = tx;
        cmd.CommandText = sql;
        foreach (var (key, value) in args) cmd.Parameters.AddWithValue(key, value);
        return cmd;
    }

    internal const string Availability = """
        SELECT units - COALESCE((SELECT SUM(quantity) FROM reservations
            WHERE sku = $sku AND state = 'active'),0)
        FROM stock WHERE sku = $sku
        """;
}
