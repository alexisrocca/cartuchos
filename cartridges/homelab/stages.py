# stages.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the launch screen says during each stage of a Local Cloud launch."""


def stage_text(stage: str) -> tuple[str, str]:
    """Title and description of a stage, or empty strings if unknown."""
    return {
        "locate": (_("Preparing…"), ""),
        "power-on": (_("Turning the Local Cloud on"), _("It can take a minute or two.")),
        "boot": (_("Waiting for the Local Cloud to start"),
                 _("It takes about a minute to boot and open Wolf.")),
        "prepare": (_("Preparing the session"), _("Wolf is opening the game on a virtual screen.")),
        "connect": (_("Connecting the stream"), _("Setting up video and audio.")),
        "wait-game": (_("Waiting for the game"), _("Sound will start when the game appears.")),
        "shaders": (_("Processing shaders"), _("Steam is preparing the game's graphics cache.")),
        "sign-in": (_("Sign in to the launcher"), _("Finish signing in on the window that opens.")),
        "video": (_("Opening the stream"), _("The session is ready to show.")),
    }.get(stage, ("", ""))
