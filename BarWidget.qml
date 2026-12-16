import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "io.github.marceloid.kb-autolayout"

  // Status read from kb-autolayout.py: one entry per real keyboard, with the
  // layout it currently types and the rule saved for it (null when none).
  property var devices: []
  property bool autoApply: true
  // The keyboard the last activelayout event named, which is the one the user
  // is typing on.
  property string typedKeyboard: ""
  property bool popupOpen: false
  property bool queried: false
  // Refresh events (layout switches, reloads, device changes) arrive in bursts
  // and collapse into one pending sync. User actions (saving a rule, toggling
  // auto) wait in a small ordered queue so distinct pending changes are not
  // dropped; only a newer change to the same setting replaces the older one.
  property bool refreshPending: false
  property var pendingActions: []
  readonly property int maxPendingActions: 8

  readonly property string script: Qt.resolvedUrl("kb-autolayout.py").toString().replace("file://", "")
  readonly property var presets: [
    { layout: "br", variant: "abnt2", label: "BR ABNT2" },
    { layout: "us", variant: "intl", label: "US INTL" },
    { layout: "us", variant: "", label: "US" },
    { layout: "pt", variant: "", label: "PT" },
    { layout: "es", variant: "", label: "ES" }
  ]

  readonly property var activeDevice: {
    for (var i = 0; i < devices.length; i++) {
      var d = devices[i]
      if (d.names && d.names.indexOf(typedKeyboard) !== -1) return d
    }
    for (var j = 0; j < devices.length; j++) {
      if (devices[j].main) return devices[j]
    }
    return devices.length > 0 ? devices[0] : null
  }
  readonly property string barLabel: activeDevice ? (activeDevice.label || "?") : ""
  readonly property bool unmapped: activeDevice ? !activeDevice.mapped : false

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // The setting an action changes: a rule is keyed by its keyboard, while
  // set-auto is a single setting of its own.
  function actionKey(args) {
    if (args[0] === "set" || args[0] === "forget") return "rule:" + String(args[1] || "")
    return String(args[0])
  }

  function runUserAction(args) {
    var key = actionKey(args)
    for (var i = pendingActions.length - 1; i >= 0; i--) {
      if (actionKey(pendingActions[i]) === key) {
        pendingActions.splice(i, 1)
        break
      }
    }
    pendingActions.push(args)
    while (pendingActions.length > maxPendingActions) pendingActions.shift()
    pump()
  }

  function pump() {
    if (proc.running) return
    if (pendingActions.length > 0) {
      start(pendingActions.shift())
      return
    }
    if (refreshPending) {
      refreshPending = false
      start(["sync"])
    }
  }

  function start(args) {
    proc.command = [script].concat(args)
    proc.running = true
    watchdog.restart()
  }

  function refresh() {
    refreshPending = true
    pump()
  }

  function setRule(base, layout, variant) {
    runUserAction(["set", base, layout, variant || ""])
  }

  function toggleAuto() {
    runUserAction(["set-auto", root.autoApply ? "off" : "on"])
  }

  function togglePopup() {
    root.popupOpen = !root.popupOpen
    if (root.popupOpen) root.refresh()
  }

  function handleStatus(text) {
    var data
    try {
      data = JSON.parse(text || "{}")
    } catch (e) {
      console.warn("kb-autolayout: bad status", e)
      return
    }
    if (!data || !Array.isArray(data.devices)) return
    if (typeof data.auto === "boolean") root.autoApply = data.auto
    root.devices = data.devices
    root.queried = true

    // Drop a keyboard that has been unplugged so the label falls back to a
    // keyboard that is still there.
    if (root.typedKeyboard !== "") {
      var still = false
      for (var i = 0; i < data.devices.length; i++) {
        if (data.devices[i].names && data.devices[i].names.indexOf(root.typedKeyboard) !== -1) still = true
      }
      if (!still) root.typedKeyboard = ""
    }
  }

  function knowsKeyboard(name) {
    for (var i = 0; i < root.devices.length; i++) {
      if (root.devices[i].names && root.devices[i].names.indexOf(name) !== -1) return true
    }
    return false
  }

  Component.onCompleted: refresh()

  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (!event || !event.name) return
      var name = String(event.name)
      if (name === "activelayout") {
        var parts = event.parse ? event.parse(2) : String(event.data || "").split(",")
        var kb = parts && parts[0] ? String(parts[0]) : ""
        if (kb !== "" && root.knowsKeyboard(kb)) root.typedKeyboard = kb
        // Also re-read the seat: Hyprland's active-keyboard flag moves with
        // the switch, and that is what labels the bar when no event names a
        // keyboard we know.
        root.refresh()
      } else if (name === "configreloaded") {
        // A reload resets per-device settings to what the config files say.
        root.refresh()
      }
    }
  }

  Connections {
    target: InputDevices
    function onChanged() { root.refresh() }
  }

  Process {
    id: proc
    stdout: StdioCollector {
      id: collector
      waitForEnd: true
      onStreamFinished: root.handleStatus(collector.text)
    }
    onExited: function(code) {
      if (code !== 0) console.warn("kb-autolayout: script exit", code)
      root.pump()
    }
  }

  // The helper bounds its own run with a deadline, and this catches a run that
  // still never returns. It is restarted on every start() and simply idles when
  // no process is running, so it cannot be stopped stale by a late exit.
  Timer {
    id: watchdog
    interval: 9000
    onTriggered: {
      if (!proc.running) return
      console.warn("kb-autolayout: helper timed out, restarting")
      proc.running = false
      root.pump()
    }
  }

  // A failed first reading is retried, and an empty list is asked about again
  // since only a device change or a reload would otherwise bring it back.
  Timer {
    interval: 10000
    running: !root.queried || root.devices.length === 0
    repeat: true
    onTriggered: root.refresh()
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰌌 " + (root.barLabel !== "" ? root.barLabel : "—")
    fontSize: Style.font.caption
    horizontalMargin: 6
    tooltipText: root.activeDevice
      ? (root.activeDevice.name + " · " + root.activeDevice.fullLabel + (root.unmapped ? " · " + strings.t("unmapped") : ""))
      : strings.t("noKeyboard")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.refresh()
      else root.togglePopup()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.popupOpen
    contentWidth: panel.fittedContentWidth(Style.space(360))
    contentHeight: panel.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(8)

      Text {
        textFormat: Text.PlainText
        text: strings.t("title")
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
      }

      Text {
        textFormat: Text.PlainText
        text: strings.t("subtitle")
        color: Commons.Color.popups.text
        opacity: 0.7
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
        width: parent.width
      }

      PanelSeparator {}

      Column {
        width: parent.width
        spacing: Style.space(10)

        Repeater {
          model: root.devices
          delegate: Column {
            width: parent.width
            spacing: Style.space(4)
            property var dev: modelData

            Row {
              width: parent.width
              spacing: Style.space(6)

              Text {
                textFormat: Text.PlainText
                text: dev.name
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                font.bold: true
                elide: Text.ElideRight
                width: parent.width - badge.width - Style.space(6)
              }

              Text {
                id: badge
                textFormat: Text.PlainText
                visible: root.activeDevice !== null && dev.base === root.activeDevice.base
                text: strings.t("active")
                color: Commons.Color.accent
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
              }
            }

            Text {
              textFormat: Text.PlainText
              text: dev.fullLabel + (dev.mapped ? "" : " · " + strings.t("unmapped"))
              color: Commons.Color.popups.text
              opacity: 0.7
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
            }

            Flow {
              width: parent.width
              spacing: Style.space(4)

              Repeater {
                model: root.presets
                delegate: Button {
                  text: modelData.label
                  selected: dev.layout === modelData.layout && (dev.variant || "") === (modelData.variant || "")
                  bordered: true
                  fontSize: Style.font.caption
                  onClicked: root.setRule(dev.base, modelData.layout, modelData.variant)
                }
              }
            }
          }
        }
      }

      PanelSeparator {}

      Button {
        width: parent.width
        text: root.autoApply ? strings.t("autoOn") : strings.t("autoOff")
        iconText: root.autoApply ? "󰄬" : "󰅖"
        bordered: true
        accent: root.autoApply ? Commons.Color.accent : Commons.Color.foreground
        onClicked: root.toggleAuto()
      }
    }
  }
}
