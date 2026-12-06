#ifdef _WIN32
#define PLATINUM_EXPORT __declspec(dllexport)
#else
#define PLATINUM_EXPORT
#endif

PLATINUM_EXPORT int platinum_add(int left, int right) {
    return left + right;
}

PLATINUM_EXPORT int platinum_is_null(void *value) {
    return value == 0;
}

PLATINUM_EXPORT _Bool platinum_invert(_Bool value) {
    return !value;
}
