.DEFAULT_GOAL := all

ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)
include $(MKFILES_ROOT)/qmacros.mk

PORT_VERSION := 0.1.0
REPO_ROOT := $(realpath ../../../../)
WORK_ROOT ?= $(HOME)/.cache/dcmtk-qnx-port
QNX_PROJECT_ROOT ?= $(WORK_ROOT)/$(CPUVARDIR)/upstream
PREFIX ?= /usr/local
CMAKE_BUILD_TYPE ?= Release
JLEVEL ?= $(or $(CMAKE_BUILD_PARALLEL_LEVEL),4)

# Keep installations outside the kit by default.
ifdef USE_INSTALL_ROOT
INSTALL_ROOT ?= $(INSTALL_ROOT_$(OS))
else
INSTALL_ROOT ?= $(WORK_ROOT)/stage
endif
BUILD_DIR := $(WORK_ROOT)/$(CPUVARDIR)/build
STAGE_DIR := $(INSTALL_ROOT)/$(CPUVARDIR)$(PREFIX)
PACKAGE_DIR := $(WORK_ROOT)/packages
PACKAGE := dcmtk-qnx-$(PORT_VERSION)-$(CPU).tar.gz

CMAKE_ARGS = -DCMAKE_TOOLCHAIN_FILE="$(PROJECT_ROOT)/qnx.nto.toolchain.cmake" \
             -DQNX_ARCH=$(CPU) -C "$(REPO_ROOT)/cmake/qnx-tryrun-answers.cmake" \
             -DCMAKE_BUILD_TYPE=$(CMAKE_BUILD_TYPE) -DCMAKE_INSTALL_PREFIX="$(PREFIX)" \
             -DBUILD_SHARED_LIBS=OFF -DDCMTK_ENABLE_CHARSET_CONVERSION=oficonv \
             -DDCMTK_WITH_ICONV=OFF -DDCMTK_WITH_STDLIBC_ICONV=OFF

.PHONY: all install package check-paths

check-paths:
	@set -eu; \
	for folder in "$(QNX_PROJECT_ROOT)" "$(BUILD_DIR)" "$(STAGE_DIR)" "$(PACKAGE_DIR)"; do \
	    resolved=$$(realpath -m -- "$$folder"); \
	    case "$$resolved" in \
	        "$(REPO_ROOT)"|"$(REPO_ROOT)"/*) \
	            echo "Use a folder outside the checkout: $$resolved" >&2; exit 2 ;; \
	    esac; \
	done

all: check-paths
	bash "$(REPO_ROOT)/scripts/fetch-upstream.sh" "$(QNX_PROJECT_ROOT)"
	cmake -S "$(QNX_PROJECT_ROOT)" -B "$(BUILD_DIR)" -G Ninja $(CMAKE_ARGS)
	cmake --build "$(BUILD_DIR)" --parallel "$(JLEVEL)" --target dump2dcm dcmdump

install: all
	install -Dm755 "$(BUILD_DIR)/bin/dump2dcm" "$(STAGE_DIR)/bin/dump2dcm"
	install -Dm755 "$(BUILD_DIR)/bin/dcmdump" "$(STAGE_DIR)/bin/dcmdump"
	install -Dm644 "$(QNX_PROJECT_ROOT)/dcmdata/data/dicom.dic" "$(STAGE_DIR)/share/dcmtk/dicom.dic"
	install -Dm644 "$(QNX_PROJECT_ROOT)/COPYRIGHT" "$(STAGE_DIR)/share/doc/dcmtk/COPYRIGHT"
	@set -eu; \
	commit=$$(git -C "$(QNX_PROJECT_ROOT)" rev-parse HEAD); \
	tag=$$(git -C "$(QNX_PROJECT_ROOT)" describe --tags --exact-match "$$commit"); \
	printf 'version=%s\narchitecture=%s\nupstream=%s %s\n' \
	    "$(PORT_VERSION)" "$(CPU)" "$$tag" "$$commit" > "$(STAGE_DIR)/BUILD-INFO"

package: install
	@set -eu; \
	mkdir -p "$(PACKAGE_DIR)"; \
	archive=$$(mktemp "$(PACKAGE_DIR)/.$(PACKAGE).XXXXXXXX"); \
	trap 'rm -f -- "$$archive"' EXIT; \
	tar -czf "$$archive" -C "$(STAGE_DIR)" BUILD-INFO bin/dump2dcm bin/dcmdump \
	    share/dcmtk/dicom.dic share/doc/dcmtk/COPYRIGHT; \
	chmod 644 "$$archive"; \
	mv -fT -- "$$archive" "$(PACKAGE_DIR)/$(PACKAGE)"; \
	printf 'Package: %s\n' "$(PACKAGE_DIR)/$(PACKAGE)"
