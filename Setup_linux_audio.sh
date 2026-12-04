#!/usr/bin/env bash
set -e

CONF_DIR="$HOME/.config/pipewire/pipewire.conf.d"
CONF_FILE="$CONF_DIR/99-vrc-companion-audio.conf"

mkdir -p "$CONF_DIR"

cat << 'EOF' > "$CONF_FILE"
context.objects = [
    { factory = adapter
        args = {
            factory.name     = support.null-audio-sink
            node.name        = "Alt_Ears_Sink"
            node.description = "Alt Ears Sink"
            media.class      = Audio/Sink
            audio.position   = [ FL FR ]
        }
    }
    { factory = adapter
        args = {
            factory.name            = support.null-audio-sink
            node.name               = "Alt_Virtual_Mic"
            node.description        = "Alt Virtual Mic"
            media.class             = Audio/Source/Virtual
            audio.position          = [ FL FR ]
            monitor.channel-volumes = true
            monitor.passthrough     = true
        }
    }
]
EOF

systemctl --user restart pipewire wireplumber
echo "Created $CONF_FILE and restarted PipeWire! Alt_Ears_Sink and Alt Virtual Mic are ready."
