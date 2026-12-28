using System.Diagnostics;
using System.Net.Http.Headers;
using System.Text;
using System.Text.RegularExpressions;

// One running service with its own database, which goes when the service is disposed.
internal sealed class Service(string dll, string root) : IAsyncDisposable
{
    private readonly DirectoryInfo data = Directory.CreateTempSubdirectory("stockroom-call-");
    private readonly StringBuilder log = new();
    private HttpClient? client;
    private Process? process;

    // Starting again keeps the database.
    public async Task Start()
    {
        Stop();
        // ModuleApps reads its manifest from the working directory.
        var manifest = Path.Combine(Path.GetDirectoryName(dll)!, "application.json");
        if (File.Exists(manifest)) File.Copy(manifest, Path.Combine(data.FullName, "application.json"), overwrite: true);
        var start = new ProcessStartInfo("dotnet", [dll, "--urls=http://127.0.0.1:0"])
        { WorkingDirectory = data.FullName, RedirectStandardOutput = true, RedirectStandardError = true };
        // The address is read from the log, so the caller's log settings must not hide it.
        foreach (var name in start.Environment.Keys.Where(k => k.StartsWith("Logging__", StringComparison.OrdinalIgnoreCase)).ToList())
            start.Environment.Remove(name);
        var ready = new TaskCompletionSource<Uri>(TaskCreationOptions.RunContinuationsAsynchronously);
        process = Process.Start(start)!;
        process.OutputDataReceived += Read;
        process.ErrorDataReceived += Read;
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        var stopped = process.WaitForExitAsync();
        var first = await Task.WhenAny(ready.Task, stopped, Task.Delay(TimeSpan.FromSeconds(30)));
        if (first != ready.Task) throw new Problem(first == stopped ? Failure() : "the service did not start within 30 seconds");
        client = new HttpClient { BaseAddress = ready.Task.Result, Timeout = TimeSpan.FromSeconds(30) };

        void Read(object _, DataReceivedEventArgs e)
        {
            lock (log) log.AppendLine(e.Data);
            if (Regex.Match(e.Data ?? "", @"Now listening on: (\S+)") is { Success: true } match) ready.TrySetResult(new Uri(match.Groups[1].Value));
        }
    }

    public async Task<string> Send(string request)
    {
        var parts = Regex.Match(request, @"^(\S+) (/\S*)((?: [\w-]+:\S*)*)(?: (.+))?$", RegexOptions.Singleline);
        if (!parts.Success) throw new Problem($"{request}: write VERB PATH [HEADER:VALUE ...] [JSON]");
        using var message = new HttpRequestMessage(new HttpMethod(parts.Groups[1].Value), parts.Groups[2].Value);
        if (parts.Groups[4].Success) message.Content = new StringContent(parts.Groups[4].Value, Encoding.UTF8, "application/json");
        foreach (var header in parts.Groups[3].Value.Split(' ', StringSplitOptions.RemoveEmptyEntries).Select(h => h.Split(':', 2)))
            if (!header[0].Equals("Content-Type", StringComparison.OrdinalIgnoreCase)) message.Headers.TryAddWithoutValidation(header[0], header[1]);
            else if (message.Content is not null) message.Content.Headers.ContentType = MediaTypeHeaderValue.Parse(header[1]);
        lock (log) log.Clear();
        using var reply = await client!.SendAsync(message);
        var text = $"{(int)reply.StatusCode} {await reply.Content.ReadAsStringAsync()}".TrimEnd();
        return (int)reply.StatusCode == 500 ? $"{text}\n{Failure()}" : text;
    }

    // The exception and the two lines after it.
    private string Failure()
    {
        lock (log)
        {
            var lines = log.ToString().ReplaceLineEndings("\n").Split('\n');
            var from = Array.FindIndex(lines, l => l.Contains("Exception"));
            return string.Join('\n', from < 0 ? lines.TakeLast(5) : lines.Skip(from).Take(3)).Replace(root + Path.DirectorySeparatorChar, "").Trim();
        }
    }

    private void Stop()
    {
        client?.Dispose();
        if (process is null) return;
        if (!process.HasExited) process.Kill();
        process.WaitForExit();
        process.Dispose();
    }

    public ValueTask DisposeAsync()
    {
        Stop();
        data.Delete(recursive: true);
        return ValueTask.CompletedTask;
    }
}
