prop() { getprop "$1"; }
# is_thor <maker> <model>: the device this kit is made for, by AYN's own maker and model properties, both required. Anything else, an unread
# property too, is not a Thor: the scripts then change nothing. The chip's own fields are reported, never required (known from one unit only).
is_thor() { [ "$1" = AYN ] && [ "$2" = "AYN Thor" ]; }
