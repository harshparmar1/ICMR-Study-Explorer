# Windows desktop Excel. Create a new workbook without overwriting any existing file.
$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8000/'
Invoke-WebRequest -UseBasicParsing -Uri ($base + 'status.csv') | Out-Null
$excel = New-Object -ComObject Excel.Application
$excel.Visible = $true
$book = $excel.Workbooks.Add(-4167)
$first = $true
foreach ($name in @('Latest','History','Reports','Status')) {
    if ($first) { $sheet = $book.Worksheets.Item(1); $first=$false }
    else { $sheet = $book.Worksheets.Add() }
    $sheet.Name = $name
    $address = $base + $name.ToLowerInvariant() + '.csv'
    $inputSource = 'Web.Contents("' + $address + '")'
    if ($name -in @('Latest','History')) {
        $path = Join-Path $PSScriptRoot ($name.ToLowerInvariant() + '.csv')
        $inputSource = 'File.Contents("' + $path + '")'
    }
    $query = 'let Source = Csv.Document(' + $inputSource + ',[Delimiter=",",Encoding=65001,QuoteStyle=QuoteStyle.Csv]), Headers = Table.PromoteHeaders(Source,[PromoteAllScalars=true])'
    if ($name -in @('Latest','History')) {
        $query += ', Typed = Table.TransformColumnTypes(Headers,{{"Value", type number}},"en-US") in Typed'
    } else { $query += ' in Headers' }
    $book.Queries.Add($name,$query) | Out-Null
    $connection = 'OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location=' + $name + ';Extended Properties=""'
    $table = $sheet.ListObjects.Add(0,$connection,$true,1,$sheet.Range('A1'))
    $qt = $table.QueryTable
    $qt.CommandType = 2
    $qt.CommandText = 'SELECT * FROM [' + $name + ']'
    $qt.Refresh($false) | Out-Null
    $qt.RefreshOnFileOpen = $true
    $qt.RefreshPeriod = 5
    $qt.AdjustColumnWidth = $false
    $sheet.Range('A:J').EntireColumn.ColumnWidth = 22
    $sheet.Range('B:B').EntireColumn.ColumnWidth = 48
    $sheet.Range('C:C').EntireColumn.ColumnWidth = 32
    $table.TableStyle = 'TableStyleMedium4'
}
$book.Worksheets.Item('Latest').Activate()
$file = Join-Path $PSScriptRoot ('ICMR_Live_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.xlsx')
$book.SaveAs($file,51)
Write-Host "Created $file"
