"""Example 3

In this example we are going to configure our loggers the same way we did in Example 2, but we'll use cde instead of
a config dict.

Notice how the app logger is a singleton object.
"""

import logging
import sys


def configure_loggers():
    # Step 1: get the root logger.
    # logging.getLogger() with no name always returns the root logger.
    root_logger = logging.getLogger()

    # Step 2: get the named logger "app".
    # This is the same singleton object that main() will get later with getLogger("app").
    app_logger = logging.getLogger("app")

    # Step 3: print this object's id so it can be compared with the id printed in main().
    # Same id means both calls returned the same logger object.
    print(f"app logger id: {hex(id(app_logger))}")

    # Step 4: create a console handler.
    # StreamHandler writes log text to a stream. sys.stdout is the console.
    stream_handler = logging.StreamHandler(stream=sys.stdout)

    # Step 5: create a formatter.
    # The formatter only decides the text layout. It does not print anything by itself.
    # style="{" means placeholders are written as {asctime}, {name}, {levelname}, {message}.
    simple_formatter = logging.Formatter(
        "SIMPLE FORMATTER: {asctime} - {name} - {levelname} - {message}",
        style="{",
    )

    # Step 6: attach the formatter to the handler.
    # From now on, this handler prints each accepted record using that format.
    stream_handler.setFormatter(simple_formatter)

    # Step 7: attach the handler to the root logger only.
    # app gets no handler of its own. Accepted app logs will propagate to root,
    # and root's console handler will print them.
    root_logger.addHandler(stream_handler)

    # Step 8: set root to DEBUG.
    # Root will accept DEBUG and higher. The console handler has no extra level,
    # so anything that reaches root can be printed.
    root_logger.setLevel(logging.DEBUG)

    # Step 9: set app to INFO.
    # app rejects DEBUG. INFO and higher are accepted, then propagate to root
    # because propagate defaults to True.
    app_logger.setLevel(logging.INFO)


def main():
    # Step 10: get the same "app" logger again.
    # getLogger("app") does not create a second logger. It returns the singleton.
    logger = logging.getLogger("app")

    # Step 11: print the id again.
    # This id should match the id printed in configure_loggers().
    print(f"app logger id: {hex(id(logger))}")

    # Step 12: send three messages to app.
    # - debug is rejected by app, so it is not printed
    # - info and warning are accepted by app, propagate to root, and print
    logger.debug("This is a debug message")
    logger.info("This is an info message")
    logger.warning("This is a warning message")


if __name__ == "__main__":
    # Step 13: configure loggers first, then send the sample messages.
    # If main() ran first, app would have no handlers and no level settings yet.
    configure_loggers()
    main()