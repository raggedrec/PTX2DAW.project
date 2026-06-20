# Builds ptdump_json, the JSON-dumping CLI used by ptx2dawproject.py.
#
# ptdump_json links against a vendored copy of zamaudio/ptformat
# (LGPL-2.1, see ptformat_vendor/COPYING.LESSER) to parse .ptx session
# files. The vendored sources are unmodified except for being copied
# into ptformat_vendor/.

CXX ?= c++
INCL = -Iptformat_vendor
STRICT = -Wall -std=c++98

all: ptdump_json

ptdump_json: ptdump_json.cc ptformat_vendor/ptformat.cc ptformat_vendor/ptformat/ptformat.h
	$(CXX) -o ptdump_json -g $(INCL) $(STRICT) ptdump_json.cc ptformat_vendor/ptformat.cc

clean:
	rm -f ptdump_json
	rm -rf ptdump_json.dSYM

.PHONY: all clean
