prop() { getprop "$1"; }
# is_thor <maker> <model>: supported AYN handhelds (AYN Thor, Odin2 Portal), by exact maker and model properties. Anything else, an unread
# property too, is refused: the scripts then change nothing. The chip's own fields are reported, never required.
is_thor() { [ "$1" = AYN ] && { [ "$2" = "AYN Thor" ] || [ "$2" = "Odin2 Portal" ]; }; }
