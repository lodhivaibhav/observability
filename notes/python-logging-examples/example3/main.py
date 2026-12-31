"""Example 3

In this example we are going to configure our loggers the same way we did in Example 2, but we'll use code instead of
a config dict.

Notice how the app logger is a singleton object.

Example 2 notes, done in code
-----------------------------
In this example, we configure two loggers, the root logger and an app logger.

In our first configuration we do the following:
1. Define a console handler, and a custom string formatter
2. Attach that handler to the root logger only, and set that logger to DEBUG level.
3. Define the app logger, setting it's level to INFO, with no handlers, but with propagation turned on (the default)

When we do this, notice that debug logs do not show up in the console, whereas info and higher logs do.
This is because the app logger is set to INFO, so debug messages will be rejected by that logger. Higher levels
however, are accepted, and therefore propagate up to the root logger, where the console handler is attached.

Example of the first configuration:
    root_logger = logging.getLogger()
    app_logger = logging.getLogger("app")
    root_logger.addHandler(stream_handler)   # handler is on root only
    root_logger.setLevel(logging.DEBUG)
    app_logger.setLevel(logging.INFO)        # app has no handlers; propagate stays True

    logger.debug("This is a debug message")     # rejected by app, not printed
    logger.info("This is an info message")      # accepted by app, printed by root
    logger.warning("This is a warning message") # accepted by app, printed by root

Sample output of the first configuration:
    app logger id: 0x7f69b238e7b0
    app logger id: 0x7f69b238e7b0
    SIMPLE FORMATTER: 2026-12-31 14:37:49,824 - app - INFO - This is an info message
    SIMPLE FORMATTER: 2026-12-31 14:37:49,825 - app - WARNING - This is a warning message

Let's tweak our configuration a bit:
1. Change app logger level to DEBUG
So now, both the root logger and app logger are set to DEBUG level.
When we do this, notice that the debug logs now show up.

Example of tweak 1:
    app_logger.setLevel(logging.DEBUG)  # was logging.INFO

Sample output after tweak 1:
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - DEBUG - This is a debug message
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - INFO - This is an info message
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - WARNING - This is a warning message

Let's tweak things a bit more:
1. Change root logger to WARNING.
So now, the root logger is set to WARNING, and the app logger is set to DEBUG.
When we do this, any debug logs sent to the app **still** get handled by the root logger, this is because the app
logger already accepted the request and propagated it up the logger chain.

Example of tweak 2:
    app_logger.setLevel(logging.DEBUG)
    root_logger.setLevel(logging.WARNING)  # was logging.DEBUG

    # A direct root.debug(...) call would still be rejected, because that record
    # is created by root itself. A debug record that already passed app is different:
    # during propagation, root's own logger level is not checked again.
    logging.getLogger().debug("root debug is rejected")

Sample output after tweak 2:
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - DEBUG - This is a debug message
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - INFO - This is an info message
    SIMPLE FORMATTER: 2026-12-31 14:37:56,581 - app - WARNING - This is a warning message

Finally, let's do one more tweak:
1. Change the app logger to disable propagation (`app_logger.propagate = False`)

When we do this, we essentially are logging to a logger that has **no** handlers, and does not propagate, so
Python logging will automatically use the "last resort" logger, which is set to WARNING level, hence we only see
log messages with levels of WARNING and up.

Example of tweak 3:
    app_logger.setLevel(logging.DEBUG)
    root_logger.setLevel(logging.WARNING)
    app_logger.propagate = False  # default was True

Sample output after tweak 3 (lastResort writes a plain message to stderr, with no SIMPLE FORMATTER text):
    This is a warning message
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
    # Example 2 does the same with handlers.console.class = logging.StreamHandler.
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
    # Example 2 YAML equivalent:
    #   loggers:
    #     root:
    #       handlers: [console]
    #     app:
    #       level: INFO
    root_logger.addHandler(stream_handler)

    # Step 8: set root to DEBUG.
    # Root will accept DEBUG and higher. The console handler has no extra level,
    # so anything that reaches root can be printed.
    #
    # Tweak 2, try later: root_logger.setLevel(logging.WARNING)
    # After app accepts a record, propagation still sends it to root's handler.
    # Root's WARNING level does not reject a record that is only passing through.
    # Example:
    #   app_logger.setLevel(logging.DEBUG)
    #   root_logger.setLevel(logging.WARNING)
    #   logging.getLogger("app").debug("This is a debug message")  # still printed
    #   logging.getLogger().debug("root debug")                    # rejected by root
    root_logger.setLevel(logging.DEBUG)

    # Step 9: set app to INFO.
    # app rejects DEBUG. INFO and higher are accepted, then propagate to root
    # because propagate defaults to True.
    #
    # Tweak 1, try later: app_logger.setLevel(logging.DEBUG)
    # Then app accepts DEBUG, the record propagates to root, and debug prints.
    # Example output:
    #   SIMPLE FORMATTER: ... - app - DEBUG - This is a debug message
    #
    # Tweak 3, try later: app_logger.propagate = False
    # app still has no handlers. With propagation off, the record never reaches
    # root's console handler, so Python uses lastResort (WARNING, stderr).
    # Example:
    #   logger.debug("This is a debug message")     # lastResort drops it
    #   logger.info("This is an info message")      # lastResort drops it
    #   logger.warning("This is a warning message") # prints: This is a warning message
    app_logger.setLevel(logging.INFO)


def main():
    # Step 10: get the same "app" logger again.
    # getLogger("app") does not create a second logger. It returns the singleton.
    logger = logging.getLogger("app")

    # Step 11: print the id again.
    # This id should match the id printed in configure_loggers().
    print(f"app logger id: {hex(id(logger))}")

    # Step 12: send three messages to app.
    # First configuration: root DEBUG, app INFO, handler on root only, propagate True.
    # - debug is rejected by app, so it never reaches root and is not printed
    # - info and warning are accepted by app, then propagate to root
    # - root has the console handler, so those two lines are printed
    #
    # Example first-configuration output:
    #   SIMPLE FORMATTER: 2026-12-31 14:37:49,824 - app - INFO - This is an info message
    #   SIMPLE FORMATTER: 2026-12-31 14:37:49,825 - app - WARNING - This is a warning message
    logger.debug("This is a debug message")
    logger.info("This is an info message")
    logger.warning("This is a warning message")


if __name__ == "__main__":
    # Step 13: configure loggers first, then send the sample messages.
    # If main() ran first, app would have no handlers and no level settings yet.
    # Python would then fall back to lastResort, same idea as Example 1.
    configure_loggers()
    main()
