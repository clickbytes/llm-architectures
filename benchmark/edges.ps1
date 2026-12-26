# Analyze source strings without loading a submitted project or executing its build targets.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ReferenceList
)

$ErrorActionPreference = 'Stop'
Add-Type -Path "$PSHOME/Microsoft.CodeAnalysis.dll", "$PSHOME/Microsoft.CodeAnalysis.CSharp.dll"
$paths = Get-Content -LiteralPath $ReferenceList -Encoding utf8 -Raw | ConvertFrom-Json -NoEnumerate
if ($paths -isnot [array] -or $paths.Count -eq 0) { throw 'Expected a trusted reference list' }
$metadata = [Microsoft.CodeAnalysis.MetadataReference[]]@(
    foreach ($path in $paths) {
        if (-not [IO.Path]::IsPathFullyQualified($path) -or [IO.Path]::GetExtension($path) -ne '.dll') {
            throw 'Supply absolute paths to trusted reference assemblies'
        }
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile($path)
    }
)
$project = [Console]::In.ReadToEnd() | ConvertFrom-Json -AsHashtable
if ($project -isnot [System.Collections.IDictionary] -or -not $project.Count) { throw 'Missing C# input' }
$implicitUsings = @"
global using System;
global using System.Collections.Generic;
global using System.IO;
global using System.Linq;
global using System.Net.Http;
global using System.Net.Http.Json;
global using System.Threading;
global using System.Threading.Tasks;
global using Microsoft.AspNetCore.Builder;
global using Microsoft.AspNetCore.Hosting;
global using Microsoft.AspNetCore.Http;
global using Microsoft.AspNetCore.Routing;
global using Microsoft.Extensions.Configuration;
global using Microsoft.Extensions.DependencyInjection;
global using Microsoft.Extensions.Hosting;
global using Microsoft.Extensions.Logging;
"@
$trees = [Microsoft.CodeAnalysis.SyntaxTree[]]@(
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($implicitUsings)
    foreach ($key in $project.Keys) {
        if ($key -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_./-]*\.cs$' -or $project[$key] -isnot [string]) {
            throw 'Expected a JSON map of C# relative paths to source strings'
        }
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($project[$key], $null, $key)
    }
)
$analysis = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('Stockroom', $trees, $metadata)
$errors = @($analysis.GetDiagnostics() | Where-Object Severity -eq Error)
if ($errors.Count) { throw "Unresolved project ($($errors.Count) errors), first diagnostic $($errors[0].Id)" }
$edges = [System.Collections.Generic.List[object]]::new()
$seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
$none = [Threading.CancellationToken]::None
$semantic = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation].GetMethods() |
    Where-Object { $_.Name -eq "GetSemanticModel" -and $_.GetParameters()[1].ParameterType -eq [bool] } |
    Select-Object -First 1
foreach ($tree in $trees) {
    if (-not $tree.FilePath) { continue }
    foreach ($trivia in $tree.GetRoot().DescendantTrivia()) {
        if ($trivia.IsDirective -and
            $trivia.GetStructure() -is [Microsoft.CodeAnalysis.CSharp.Syntax.IfDirectiveTriviaSyntax]) {
            throw 'Conditional compilation requires a build-specific dependency review'
        }
    }
    $model = $semantic.Invoke($analysis, @($tree, $false))
    foreach ($node in $tree.GetRoot().DescendantNodes()) {
        if ($node -isnot [Microsoft.CodeAnalysis.CSharp.Syntax.SimpleNameSyntax]) { continue }
        $info = [Microsoft.CodeAnalysis.CSharp.CSharpExtensions]::GetSymbolInfo($model, $node, $none)
        $symbol = $info.Symbol
        if ($null -eq $symbol) { continue }
        $type = switch ([string]$symbol.Kind) {
            NamedType { $symbol }
            Method { $symbol.ContainingType }
            Property { $symbol.ContainingType }
            Field { $symbol.ContainingType }
            Event { $symbol.ContainingType }
        }
        if ($null -eq $type) { continue }
        $type = $type.OriginalDefinition
        $name = $type.Name
        if ($type.ContainingNamespace -and -not $type.ContainingNamespace.IsGlobalNamespace) {
            $name = $type.ContainingNamespace.ToString() + '.' + $name
        }
        $targets = @($type.DeclaringSyntaxReferences | ForEach-Object { $_.SyntaxTree.FilePath })
        if (-not $targets.Count) {
            if ($name -cnotlike 'Microsoft.Data.Sqlite.*') { continue }
            $targets = @($null)
        }
        foreach ($target in $targets) {
            if ($target -ceq $tree.FilePath) { continue }
            if ($seen.Add("$($tree.FilePath)|$target|$name")) {
                $edges.Add([ordered]@{source=$tree.FilePath; target=$target; symbol=$name})
            }
        }
    }
}
ConvertTo-Json -InputObject $edges.ToArray() -Depth 3 -Compress
