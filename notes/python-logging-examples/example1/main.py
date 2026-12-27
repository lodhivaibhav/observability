"""Example 1

In this example we just create a root logger with no configuration, and log to that root logger, to see what happens.
Note: as I mentioned in the concepts video, we do not normally log to the root logger, but here I just want to show you
the default configuration for the root logger, as well as the "last resort" functionality.

The default configuration for the root logger is a WARNING level, and no handlers, with last resort turned on.
"""

import logging

# With last resort on (the default)
# as there is no name then this is root logger
logger = logging.getLogger()

# Inspect root logger configuration
# so we can see in the print there are no handlers attached to logger
print(f"{logger.hasHandlers()=}") # -> logger.hasHandlers()=False
print(f"{logger.getEffectiveLevel()=}, {logging.WARNING=}") # -> logger.getEffectiveLevel()=30, logging.WARNING=30


# lastResort is Python’s backup handler for when a log record has nowhere else to go.

# By default the root logger has:

# level WARNING (30)
# no handlers
# lastResort turned on


# Send various level log messages to the root logger
logger.debug("This is a debug message") # they will not get printed as they are lower then WARNING (30)
logger.info("This is an info message")  # they will not get printed as they are lower then WARNING (30)
logger.warning("This is a warning message")
logger.error("This is an error message")
logger.critical("This is a critical message")


# Turn off last resort handler:
logging.lastResort = False
# when it is off/False we will get message like
# -> No handlers could be found for logger "root" 
logger.warning("This is a warning message")
logger.error("This is an error message")
logger.critical("This is a critical message")