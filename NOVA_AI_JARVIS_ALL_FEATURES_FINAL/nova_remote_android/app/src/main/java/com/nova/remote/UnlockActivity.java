package com.nova.remote;

import android.app.Activity;
import android.app.KeyguardManager;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.WindowManager;
import android.widget.TextView;

/** User opens this activity from the visible unlock-request notification. */
public class UnlockActivity extends Activity {
    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        if(LocalLinkService.current==null
                || !MainActivity.prefs(this).getBoolean("local_link_enabled",false)
                || !LocalLinkService.notificationsVisible(this)
                || getIntent().getLongExtra("expires",0)<SystemClock.elapsedRealtime()){
            finish();return;
        }
        if(Build.VERSION.SDK_INT>=27){setShowWhenLocked(true);setTurnScreenOn(true);}
        else getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED|WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        TextView text=new TextView(this);
        text.setPadding(32,48,32,32);
        text.setText("NOVA • Unlock your phone using Android's own authentication screen.");
        setContentView(text);
        KeyguardManager keyguard=getSystemService(KeyguardManager.class);
        if(!keyguard.isKeyguardLocked()){finish();return;}
        keyguard.requestDismissKeyguard(this,new KeyguardManager.KeyguardDismissCallback(){
            @Override public void onDismissSucceeded(){finish();}
            @Override public void onDismissCancelled(){finish();}
            @Override public void onDismissError(){finish();}
        });
    }
}
