/* SPDX-License-Identifier: MIT */
#ifndef SONGS_H
#define SONGS_H

#include <stddef.h>

struct mss_song {
    const char *name;
    const unsigned char *data;
    size_t size;
};

extern const struct mss_song mss_songs[];
extern const int mss_song_count;

#endif
