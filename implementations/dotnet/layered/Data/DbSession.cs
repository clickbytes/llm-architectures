using System.Data.Common;
using Microsoft.Data.Sqlite;

internal sealed class DbSession : IDisposable
{
    private readonly SqliteConnection connection = Storage.Open();
    private SqliteTransaction? transaction;

    // Immediate: holds the write lock before the first read, so a check stays valid until commit.
    public DbTransaction BeginTransaction() => transaction = connection.BeginTransaction(deferred: false);

    public SqliteCommand Sql(string sql, params (string Key, object Value)[] args) =>
        connection.Sql(sql, transaction, args);

    public void Dispose() => connection.Dispose();
}
