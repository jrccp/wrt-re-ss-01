include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-usbip-control
PKG_VERSION:=0.3.1
PKG_RELEASE:=1
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-usbip-control
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=USB/IP multi-device control center
  DEPENDS:=+luci-base +rpcd +firewall4 +usbip-client +usbip-server +flock +ip-full +jsonfilter +jshn
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/usbip-gateway.c ./LICENSE $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CPPFLAGS) $(TARGET_CFLAGS) $(TARGET_LDFLAGS) -std=gnu11 -Wall -Wextra -Werror $(PKG_BUILD_DIR)/usbip-gateway.c -o $(PKG_BUILD_DIR)/usbip-gateway
endef

define Package/luci-app-usbip-control/install
	$(INSTALL_DIR) $(1)/www $(1)/usr/sbin
	$(CP) ./htdocs/* $(1)/www/
	$(CP) ./root/* $(1)/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/usbip-gateway $(1)/usr/sbin/
endef

$(eval $(call BuildPackage,luci-app-usbip-control))
