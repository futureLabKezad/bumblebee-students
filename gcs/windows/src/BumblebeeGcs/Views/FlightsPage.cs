// Copyright 2026 FutureLab
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

using BumblebeeGcs.Controls;
using BumblebeeGcs.Logic;
using BumblebeeGcs.Services;
using BumblebeeGcs.Theme;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace BumblebeeGcs.Views;

/// <summary>
/// «Flights»: the records of the flights. The drone records every flight by itself; the app
/// takes each record after the flight (FlightsSync, running for every section), checks it and
/// keeps it in the archive on this PC. Here: the list, where each flight is (on the drone /
/// transferring / in the archive), a zip of a flight, and removing a flight from the archive
/// (to the Recycle Bin, after a question). Nothing here changes the drone.
/// </summary>
public sealed class FlightsPage : Grid
{
    private readonly FlightsSync _sync;
    private readonly IRecycler _bin = new RecycleBin();
    private readonly StackPanel _rows = new() { Spacing = Palette.S2 };
    private readonly TextBlock _droneLine = Ui.Text("", Fonts.Body, Palette.Muted);
    private readonly TextBlock _archiveLine = Ui.Text("", Fonts.Label, Palette.Muted);
    private readonly StatusBanner _banner = new();
    private readonly Action _onChanged;
    private bool _gone;

    public FlightsPage(FlightsSync sync)
    {
        _sync = sync;
        var dq = Microsoft.UI.Dispatching.DispatcherQueue.GetForCurrentThread();
        _onChanged = () => dq.TryEnqueue(Render);

        var open = Ui.GhostButton("Open the archive folder", OpenArchive);
        var header = Ui.SpaceBetween(Ui.VStack(Palette.S1, Ui.Text("Flights", Fonts.Title, Palette.Text), _droneLine, _archiveLine), open);
        var card = new PanelCard("Flight records", IconGlyphs.Flights, _rows);
        var host = Ui.VStack(Palette.S4, header, _banner, card);
        host.Margin = new Thickness(Palette.S5);
        Children.Add(new ScrollViewer { Content = host, VerticalScrollBarVisibility = ScrollBarVisibility.Auto });

        _sync.Changed += _onChanged;
        Unloaded += (_, _) => { _gone = true; _sync.Changed -= _onChanged; };
        _sync.ShowArchive();
    }

    private void OpenArchive()
    {
        try
        {
            Directory.CreateDirectory(_sync.Archive.Root);
            _ = Windows.System.Launcher.LaunchFolderPathAsync(_sync.Archive.Root);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { _banner.Show("The archive folder cannot be opened: " + e.Message, StatusBanner.Kind.Error); }
    }

    private void Render()
    {
        if (_gone) return;
        var listing = _sync.Listing;
        _droneLine.Text = listing is null
            ? "Drone: " + _sync.DroneNote
            : "Drone storage: " + (listing.FreeBytes is { } f ? FlightArchive.Size(f) + " free" : "free space unknown")
              + (listing.TotalBytes is { } t ? " of " + FlightArchive.Size(t) : "")
              + (listing.Closing is not null ? " · the last flight is being closed" : "");
        _archiveLine.Text = "Archive on this PC: " + _sync.Archive.Root;
        if (listing?.Warning is { } w) _banner.Show(w, StatusBanner.Kind.Caution);
        else if (_sync.LastProblem.Length > 0) _banner.Show(_sync.LastProblem, StatusBanner.Kind.Error);
        else _banner.Hide();

        _rows.Children.Clear();
        if (_sync.Views.Count == 0)
        {
            _rows.Children.Add(Ui.Text("No flights yet. A flight started from «Flight» is recorded by the drone and taken here after it ends.",
                Fonts.Body, Palette.Muted));
            return;
        }
        foreach (var v in _sync.Views) _rows.Children.Add(Row(v));
    }

    private UIElement Row(FlightView v)
    {
        var progress = _sync.Progress is { } p && p.Id == v.Id && p.Total > 0 ? " " + (int)(100.0 * p.Done / p.Total) + " %" : "";
        var (statusColor, statusText) = v.Status switch
        {
            FlightStatus.InArchive => (Palette.Ok, FlightArchive.StatusText(v.Status)),
            FlightStatus.InArchiveNotTold => (Palette.Ok, FlightArchive.StatusText(v.Status)),
            FlightStatus.Transferring => (Palette.Accent2, FlightArchive.StatusText(v.Status) + progress),
            FlightStatus.VerifyError or FlightStatus.Damaged => (Palette.Danger, FlightArchive.StatusText(v.Status)),
            _ => (Palette.Muted, FlightArchive.StatusText(v.Status) + progress),
        };
        var result = v.Ok switch
        {
            true => v.Reason.Length > 0 ? v.Reason : "ok",
            false => v.Reason.Length > 0 ? v.Reason : "not ok",
            _ => v.Status == FlightStatus.NotReady ? "…" : v.Reason,
        };
        var title = Ui.Text(FlightArchive.When(v.StartedWall, v.Id), Fonts.BodyStrong, Palette.Text);
        var facts = Ui.Text(
            (v.DurationS is { } d ? "flight " + d.ToString("0", System.Globalization.CultureInfo.InvariantCulture) + " s" : "no flight time")
            + " · " + FlightArchive.Size(v.TotalSize) + " · PX4 log " + (v.Ulog ? "yes" : "no") + " · " + result,
            Fonts.Label, v.Ok == false ? Palette.Warn : Palette.Muted);
        var id = Ui.Text(v.Id, Fonts.MonoSmall, Palette.Muted);
        var left = Ui.VStack(Palette.S0, title, facts, id);

        var zip = Ui.GhostButton("Save zip", () => SaveZip(v));
        var del = Ui.GhostButton("Delete…", () => _ = DeleteAsync(v));
        zip.IsEnabled = del.IsEnabled = v.InArchive;
        var right = Ui.HStack(Palette.S2, Ui.Text(statusText, Fonts.BodyMed, statusColor), zip, del);
        right.VerticalAlignment = VerticalAlignment.Center;

        return new Border
        {
            BorderBrush = Palette.Brush(Palette.Hairline),
            BorderThickness = new Thickness(0, 0, 0, 1),
            Padding = new Thickness(0, Palette.S2, 0, Palette.S2),
            Child = Ui.SpaceBetween(left, right),
        };
    }

    private void SaveZip(FlightView v)
    {
        try
        {
            var folder = Path.Combine(_sync.Archive.Root, "_zip");
            Directory.CreateDirectory(folder);
            var path = Path.Combine(folder, v.Id + ".zip");
            _sync.Archive.ExportZip(v.Id, path);
            _banner.Show("Saved: " + path, StatusBanner.Kind.Success);
            _ = Windows.System.Launcher.LaunchFolderPathAsync(folder);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException or ArgumentException)
        {
            _banner.Show("The zip was not saved: " + e.Message, StatusBanner.Kind.Error);
        }
    }

    private async Task DeleteAsync(FlightView v)
    {
        if (XamlRoot is null) return;
        var dlg = new ContentDialog
        {
            XamlRoot = XamlRoot,
            Title = "Delete this flight from the archive?",
            Content = FlightArchive.When(v.StartedWall, v.Id) + " · " + FlightArchive.Size(v.TotalSize) + "\n" + v.Id + "\n\n"
                      + "Its folder on this PC goes to the Recycle Bin, and the app will not take this flight again. "
                      + "The drone is not changed now; it knows the flight was taken and removes its own copy later, when it needs the space.",
            PrimaryButtonText = "Delete",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Close,
            RequestedTheme = ElementTheme.Dark,
        };
        bool yes;
        try { yes = await dlg.ShowAsync() == ContentDialogResult.Primary; }
        catch { return; }
        if (!yes || _gone) return;
        try
        {
            _sync.Archive.Delete(v.Id, _bin);
            _banner.Show("Moved to the Recycle Bin: " + v.Id, StatusBanner.Kind.Info);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException or ArgumentException)
        {
            _banner.Show("The flight was not deleted: " + e.Message, StatusBanner.Kind.Error);
        }
        _sync.ShowArchive();
    }
}
