// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed class LanCharacterChoice
{
    internal readonly int? Id;
    private readonly string label;

    internal LanCharacterChoice(int? id, string label) { Id = id; this.label = label; }
    public override string ToString() { return label; }
}

internal sealed class LanRoomWindow : Form
{
    private readonly Color field = Color.FromArgb(46, 50, 58), gold = Color.FromArgb(224, 182, 105);
    private readonly TextBox invite = new TextBox(), player = new TextBox();
    private readonly Label status = new Label(), heading = new Label(), guide = new Label();
    private readonly Label guests = new Label();
    private readonly Label playerLabel = new Label();
    private readonly ComboBox character = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, FlatStyle = FlatStyle.Flat };
    private readonly FlowLayoutPanel actions = new FlowLayoutPanel();
    private readonly Button primary, copy = new Button();
    private readonly Timer refresh = new Timer { Interval = 3000 };
    private bool busy, opened;
    private string invitation = "";

    internal static string TextFor(string key) { return LanRoomText.Get(key, LanguageSupport.Current); }

    private LanRoomWindow(bool hosting)
    {
        Text = TextFor(hosting ? "lan_room" : "lan_join");
        Font = new Font("Microsoft YaHei UI", 9);
        BackColor = Color.FromArgb(29, 32, 38);
        ForeColor = Color.FromArgb(242, 238, 228);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = hosting ? FormStartPosition.CenterScreen : FormStartPosition.CenterParent;
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(565, hosting ? 226 : 372);
        MinimizeBox = MaximizeBox = false;
        ShowInTaskbar = hosting;

        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(22, 18, 22, 16), RowCount = hosting ? 5 : 10, ColumnCount = 1 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        foreach (int height in hosting ? new[] { 37, 44, 29, 44 } : new[] { 36, 45, 23, 32, 23, 34, 0, 0, 44 })
            layout.RowStyles.Add(height == 0 ? new RowStyle(SizeType.AutoSize) : new RowStyle(SizeType.Absolute, height));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));

        heading.Dock = guide.Dock = DockStyle.Fill;
        heading.Text = TextFor(hosting ? "lan_wait" : "lan_join");
        guide.Text = TextFor(hosting ? "lan_open_guide" : "lan_join_guide");
        heading.Font = new Font(Font.FontFamily, 16, FontStyle.Bold);
        layout.Controls.Add(heading, 0, 0);
        layout.Controls.Add(guide, 0, 1);
        if (hosting)
        {
            guests.Dock = DockStyle.Fill;
            guests.ForeColor = Color.FromArgb(179, 191, 185);
            layout.Controls.Add(guests, 0, 2);
        }
        else
        {
            layout.Controls.Add(LabelFor("lan_invite"), 0, 2);
            layout.Controls.Add(LabelFor("lan_role"), 0, 4);
            StyleField(character, TextFor("lan_role"));
            layout.Controls.Add(character, 0, 5);
            playerLabel.Text = TextFor("lan_name");
            playerLabel.AutoSize = true;
            layout.Controls.Add(playerLabel, 0, 6);
            StyleField(invite, TextFor("lan_invite"));
            invite.MaxLength = 512;
            StyleField(player, TextFor("lan_name"));
            player.MaxLength = 24;
            layout.Controls.Add(invite, 0, 3);
            layout.Controls.Add(player, 0, 7);
        }
        actions.Dock = DockStyle.Fill;
        actions.FlowDirection = FlowDirection.RightToLeft;
        actions.WrapContents = false;
        primary = new Button();
        StyleButton(primary, hosting ? "lan_open" : "lan_connect_play", true);
        if (hosting)
        {
            StyleButton(copy, "lan_copy", true);
            actions.Controls.Add(copy);
        }
        actions.Controls.Add(primary);
        if (!hosting) AddCancelButton();
        int actionRow = hosting ? 3 : 8;
        layout.Controls.Add(actions, 0, actionRow);
        status.Dock = DockStyle.Fill;
        status.AutoEllipsis = true;
        layout.Controls.Add(status, 0, actionRow + 1);
        Controls.Add(layout);
        AcceptButton = primary;
        FormClosing += (s, e) => { if (busy && e.CloseReason == CloseReason.UserClosing) e.Cancel = true; };
        FormClosed += (s, e) => refresh.Dispose();
    }

    private void AddCancelButton()
    {
        var cancel = new Button { DialogResult = DialogResult.Cancel };
        StyleButton(cancel, "launcher_cancel", false);
        actions.Controls.Add(cancel);
        CancelButton = cancel;
    }

    internal LanRoomWindow(string suggestedName, List<LanCharacterChoice> choices, string previousInvite = "",
        Process previousGame = null, int? previousCharacter = null, bool saved = false) : this(false)
    {
        player.Text = suggestedName;
        invite.Text = previousInvite;
        foreach (var choice in choices) character.Items.Add(choice);
        character.Items.Add(new LanCharacterChoice(null, TextFor("lan_host_save")));
        character.SelectedIndexChanged += (s, e) =>
        {
            bool hostSave = !SelectedCharacter.HasValue;
            player.Visible = playerLabel.Visible = hostSave;
            int height = hostSave ? 372 : 318;
            if (IsHandleCreated)
                using (var graphics = CreateGraphics()) height = (int)Math.Ceiling(height * graphics.DpiY / 96);
            ClientSize = new Size(ClientSize.Width, height);
            guide.Text = previousGame == null
                ? TextFor(hostSave ? "lan_join_guide" : "lan_carry_guide")
                : TextFor(hostSave ? "lan_disconnected"
                    : saved ? "lan_saved_disconnect" : "lan_carry_disconnect");
        };
        character.SelectedIndex = previousGame == null ? 0
            : (previousCharacter.HasValue ? choices.FindIndex(choice => choice.Id == previousCharacter) : choices.Count);
        if (character.SelectedIndex < 0) character.SelectedIndex = choices.Count;
        if (previousGame != null)
        {
            Text = heading.Text = TextFor("lan_reconnect");
            StyleButton(primary, "lan_reconnect", true);
            StartPosition = FormStartPosition.CenterScreen;
            ShowInTaskbar = true;
            TopMost = true;
        }
        primary.Click += async (s, e) => await Work(async () =>
        {
            await Dnf60Control.StartLanGuest(invite.Text.Trim(), player.Text, SelectedCharacter, choices, SetStatus, previousGame);
            DialogResult = DialogResult.OK;
        });
    }

    private int? SelectedCharacter
    {
        get { var choice = character.SelectedItem as LanCharacterChoice; return choice == null ? null : choice.Id; }
    }

    internal LanRoomWindow(Func<string, Dictionary<string,object>, Dictionary<string,object>> request) : this(true)
    {
        Action<Dictionary<string,object>> apply = result =>
        {
            bool previous = opened;
            opened = Convert.ToBoolean(result["open"]);
            invitation = opened ? Convert.ToString(result["invite"]) : "";
            if (previous != opened) status.Text = "";
            heading.Text = TextFor(opened ? "lan_opened" : "lan_offline");
            heading.ForeColor = opened ? Color.FromArgb(161, 225, 180) : ForeColor;
            guide.Text = TextFor(opened ? "lan_host_guide" : "lan_open_guide");
            guests.Text = opened ? String.Format(TextFor("lan_players"), result["guests"]) : "";
            copy.Visible = opened;
            StyleButton(primary, opened ? "lan_close" : "lan_open", !opened);
            AcceptButton = opened ? copy : primary;
        };
        primary.Click += async (s, e) =>
        {
            await Work(async () =>
            {
                SetStatus("lan_wait");
                apply(await Task.Run(() => request(opened ? "close" : "open", new Dictionary<string,object>())));
            });
        };
        copy.Click += (s, e) =>
        {
            try { Clipboard.SetText(invitation); SetStatus("lan_copied"); }
            catch (System.Runtime.InteropServices.ExternalException error) { SetStatus(error.Message); }
        };
        Func<Task> update = () => Work(async () => apply(await Task.Run(() => request("status", new Dictionary<string,object>()))));
        Shown += async (s, e) => { await update(); if (!IsDisposed) refresh.Start(); };
        refresh.Tick += async (s, e) =>
        {
            if (busy) return;
            if (!Dnf60Control.HasGameClient()) { Close(); return; }
            if (opened) await update();
        };
        copy.Visible = false;
        UpdateActions();
    }

    private async Task Work(Func<Task> operation)
    {
        if (busy) return;
        busy = true;
        UpdateActions();
        try { await operation(); }
        catch (Exception error) { SetStatus(error.Message); }
        finally { busy = false; if (!IsDisposed) UpdateActions(); }
    }

    private void UpdateActions()
    {
        primary.Enabled = invite.Enabled = player.Enabled = character.Enabled = !busy;
        copy.Enabled = !busy && opened && !String.IsNullOrEmpty(invitation);
        var cancel = CancelButton as Button;
        if (cancel != null) cancel.Enabled = !busy;
    }

    private void SetStatus(string message)
    {
        if (IsDisposed) return;
        if (InvokeRequired) { BeginInvoke((Action)(() => SetStatus(message))); return; }
        status.Text = TextFor(message);
    }

    private Label LabelFor(string key) { return new Label { Text = TextFor(key), Dock = DockStyle.Fill }; }

    private void StyleField(Control control, string label)
    {
        control.Dock = DockStyle.Top;
        control.AccessibleName = label;
        control.BackColor = field;
        control.ForeColor = ForeColor;
        if (control is TextBox) ((TextBox)control).BorderStyle = BorderStyle.FixedSingle;
    }

    private void StyleButton(Button button, string key, bool emphasize)
    {
        button.Text = TextFor(key);
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderSize = 0;
        button.BackColor = emphasize ? gold : field;
        button.ForeColor = emphasize ? BackColor : ForeColor;
        button.Size = new Size(145, 35);
    }
}
