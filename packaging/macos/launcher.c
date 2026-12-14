/* Contents/MacOS/Video Fetch: start the bundled Python with the window script.
 *
 * Embedding the interpreter keeps the app bundle as the running program, so
 * macOS uses its name, icon and Info.plist (including the Downloads usage
 * description) for the window and for files the run saves. The interpreter is
 * isolated from the user's Python settings and runs Resources/app/mac_window.py.
 */
#include <Python.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TEXT(value) #value
#define VERSION_TEXT(value) TEXT(value)

static int fail(PyConfig *config, PyStatus status) {
    PyConfig_Clear(config);
    if (PyStatus_IsExit(status)) {
        return status.exitcode;
    }
    Py_ExitStatusException(status);
    return 1;
}

int main(int argc, char **argv) {
    char executable[PATH_MAX], resolved[PATH_MAX], resources[PATH_MAX];
    char home[PATH_MAX], python[PATH_MAX], script[PATH_MAX];
    uint32_t size = sizeof executable;
    (void)argc;
    if (_NSGetExecutablePath(executable, &size) != 0 || realpath(executable, resolved) == NULL) {
        fprintf(stderr, "Video Fetch could not locate its application bundle.\n");
        return 1;
    }
    /* resolved is Video Fetch.app/Contents/MacOS/Video Fetch. dirname may
     * return its own storage, so copy each result before the next call. */
    char macos[PATH_MAX], contents[PATH_MAX];
    strlcpy(macos, dirname(resolved), sizeof macos);
    strlcpy(contents, dirname(macos), sizeof contents);
    if (snprintf(resources, sizeof resources, "%s/Resources", contents) >= (int)sizeof resources ||
        snprintf(home, sizeof home, "%s/python", resources) >= (int)sizeof home ||
        snprintf(python, sizeof python, "%s/python/bin/python3." VERSION_TEXT(PY_MINOR_VERSION), resources) >= (int)sizeof python ||
        snprintf(script, sizeof script, "%s/app/mac_window.py", resources) >= (int)sizeof script) {
        fprintf(stderr, "Video Fetch is installed in a folder with too long a path.\n");
        return 1;
    }

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;
    PyStatus status = PyConfig_SetBytesString(&config, &config.home, home);
    if (PyStatus_Exception(status)) return fail(&config, status);
    /* The worker and yt-dlp run as separate processes of this interpreter. */
    status = PyConfig_SetBytesString(&config, &config.executable, python);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetBytesString(&config, &config.program_name, argv[0]);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetBytesString(&config, &config.run_filename, script);
    if (PyStatus_Exception(status)) return fail(&config, status);
    /* Launch Services may add its own arguments. The window takes none. */
    char *arguments[] = {script};
    status = PyConfig_SetBytesArgv(&config, 1, arguments);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) return fail(&config, status);
    PyConfig_Clear(&config);
    return Py_RunMain();
}
