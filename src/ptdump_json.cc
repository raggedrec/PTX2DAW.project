/*
 * ptdump_json - dump a ProTools session's parsed track/region/audiofile
 * structure as JSON, using the libptformat API.
 *
 * Built against zamaudio/ptformat (LGPL-2.1).
 */
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include "ptformat/ptformat.h"

static void json_escape(const std::string& s, std::string& out) {
	for (size_t i = 0; i < s.size(); ++i) {
		unsigned char c = s[i];
		switch (c) {
			case '"': out += "\\\""; break;
			case '\\': out += "\\\\"; break;
			case '\n': out += "\\n"; break;
			case '\r': out += "\\r"; break;
			case '\t': out += "\\t"; break;
			default:
				if (c < 0x20) {
					char buf[8];
					snprintf(buf, sizeof(buf), "\\u%04x", c);
					out += buf;
				} else {
					out += (char)c;
				}
		}
	}
}

static std::string jstr(const std::string& s) {
	std::string out = "\"";
	json_escape(s, out);
	out += "\"";
	return out;
}

int main(int argc, char **argv) {
	if (argc < 2) {
		fprintf(stderr, "usage: %s <file.ptx> [targetsr]\n", argv[0]);
		return 1;
	}
	std::string path = argv[1];
	// targetsr controls libptformat's _ratefactor = targetrate / sessionrate,
	// which scales every position/length. To emit positions in the session's
	// NATIVE sample units (ratefactor == 1.0), the target rate must equal the
	// session rate -- but that isn't known until after load(). So: if the
	// caller didn't pass an explicit target rate, load once to discover the
	// session rate, then reload with targetsr == sessionrate. This keeps the
	// JSON rate-independent (consumers divide by sessionrate to get seconds).
	bool explicit_sr = argc > 2;
	int64_t targetsr = explicit_sr ? atoll(argv[2]) : 48000;

	PTFFormat ptf;
	int ret = ptf.load(path, targetsr);
	if (ret != 0) {
		fprintf(stderr, "load() failed: %d\n", ret);
		return 1;
	}
	if (!explicit_sr && ptf.sessionrate() > 0 && ptf.sessionrate() != targetsr) {
		targetsr = ptf.sessionrate();
		ret = ptf.load(path, targetsr);
		if (ret != 0) {
			fprintf(stderr, "load() (rate-matched pass) failed: %d\n", ret);
			return 1;
		}
	}

	printf("{\n");
	printf("  \"version\": %d,\n", ptf.version());
	printf("  \"sessionrate\": %lld,\n", (long long)ptf.sessionrate());
	printf("  \"path\": %s,\n", jstr(ptf.path()).c_str());

	printf("  \"audiofiles\": [\n");
	const std::vector<PTFFormat::wav_t>& wavs = ptf.audiofiles();
	for (size_t i = 0; i < wavs.size(); ++i) {
		const PTFFormat::wav_t& w = wavs[i];
		printf("    {\"index\": %u, \"filename\": %s, \"posabsolute\": %lld, \"length\": %lld}%s\n",
			w.index, jstr(w.filename).c_str(),
			(long long)w.posabsolute, (long long)w.length,
			(i + 1 < wavs.size()) ? "," : "");
	}
	printf("  ],\n");

	printf("  \"regions\": [\n");
	const std::vector<PTFFormat::region_t>& regs = ptf.regions();
	for (size_t i = 0; i < regs.size(); ++i) {
		const PTFFormat::region_t& r = regs[i];
		printf("    {\"index\": %u, \"name\": %s, \"startpos\": %lld, "
			"\"sampleoffset\": %lld, \"length\": %lld, \"wav_index\": %u, \"wav_filename\": %s}%s\n",
			r.index, jstr(r.name).c_str(),
			(long long)r.startpos, (long long)r.sampleoffset, (long long)r.length,
			r.wave.index, jstr(r.wave.filename).c_str(),
			(i + 1 < regs.size()) ? "," : "");
	}
	printf("  ],\n");

	printf("  \"tracks\": [\n");
	const std::vector<PTFFormat::track_t>& trks = ptf.tracks();
	for (size_t i = 0; i < trks.size(); ++i) {
		const PTFFormat::track_t& t = trks[i];
		printf("    {\"track_index\": %u, \"track_name\": %s, \"playlist\": %u, "
			"\"region_index\": %u, \"region_name\": %s, \"startpos\": %lld, "
			"\"sampleoffset\": %lld, \"length\": %lld, \"wav_index\": %u, \"wav_filename\": %s}%s\n",
			t.index, jstr(t.name).c_str(), t.playlist,
			t.reg.index, jstr(t.reg.name).c_str(),
			(long long)t.reg.startpos, (long long)t.reg.sampleoffset, (long long)t.reg.length,
			t.reg.wave.index, jstr(t.reg.wave.filename).c_str(),
			(i + 1 < trks.size()) ? "," : "");
	}
	printf("  ],\n");

	printf("  \"midiregions\": [\n");
	const std::vector<PTFFormat::region_t>& mregs = ptf.midiregions();
	for (size_t i = 0; i < mregs.size(); ++i) {
		const PTFFormat::region_t& r = mregs[i];
		printf("    {\"index\": %u, \"name\": %s, \"startpos\": %lld, \"length\": %lld, \"notes\": [\n",
			r.index, jstr(r.name).c_str(), (long long)r.startpos, (long long)r.length);
		for (size_t j = 0; j < r.midi.size(); ++j) {
			const PTFFormat::midi_ev_t& m = r.midi[j];
			printf("      {\"pos\": %llu, \"length\": %llu, \"note\": %u, \"velocity\": %u}%s\n",
				(unsigned long long)m.pos, (unsigned long long)m.length, m.note, m.velocity,
				(j + 1 < r.midi.size()) ? "," : "");
		}
		printf("    ]}%s\n", (i + 1 < mregs.size()) ? "," : "");
	}
	printf("  ],\n");

	printf("  \"miditracks\": [\n");
	const std::vector<PTFFormat::track_t>& mtrks = ptf.miditracks();
	for (size_t i = 0; i < mtrks.size(); ++i) {
		const PTFFormat::track_t& t = mtrks[i];
		printf("    {\"track_index\": %u, \"track_name\": %s, \"region_index\": %u, \"startpos\": %lld}%s\n",
			t.index, jstr(t.name).c_str(), t.reg.index, (long long)t.reg.startpos,
			(i + 1 < mtrks.size()) ? "," : "");
	}
	printf("  ]\n");

	printf("}\n");
	return 0;
}
